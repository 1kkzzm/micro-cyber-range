"""Integration test thật: cần root + Docker + image đã build.

Chạy: sudo -E uv run pytest orchestrator/tests -m privileged
"""

from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.privileged
@pytest.mark.parametrize("legacy", [False, True])
def test_colliding_short_id_cannot_remove_a_running_lab(legacy):
    from pyroute2 import IPRoute

    from orchestrator import naming
    from orchestrator.engine import Orchestrator
    from orchestrator.exceptions import NetworkError
    from orchestrator.topology import load_topology

    path = ROOT / "topologies/examples/3-node-ping.yaml"
    topo = load_topology(path)
    sid = str(uuid4())
    other = sid[:6] + ("0" if sid[6] != "0" else "1") + sid[7:]
    orch = Orchestrator()
    try:
        state = orch.provision(sid, topo, base_dir=path.parent)
        managed = orch.net.list_managed(sid)
        expected_bridges = {network.bridge for network in state.networks.values()}
        expected_veths = {
            naming.veth_host_name(sid, i, j)
            for i, node in enumerate(topo.nodes)
            for j in range(len(node.interfaces))
        }
        assert set(managed["bridges"]) == expected_bridges
        assert set(managed["veths"]) == expected_veths
        if legacy:
            # Simulate links created before UUID aliases, retaining the original Docker labels.
            with IPRoute() as ipr:
                for name in managed["bridges"] + managed["veths"]:
                    ipr.link("set", index=ipr.link_lookup(ifname=name)[0], ifalias="")
            assert orch.net.list_managed(sid) == {"bridges": [], "veths": []}
        with pytest.raises(NetworkError):
            orch.provision(other, topo, base_dir=path.parent)
        orch.teardown(other)
        host = orch.runtime.get(state.nodes["h1"].container_id)
        assert orch.runtime.exec(host, ["ping", "-c1", "-W2", "10.0.2.10"]).exit_code == 0
    finally:
        orch.teardown(sid)
    with IPRoute() as ipr:
        for network in state.networks.values():
            assert not ipr.link_lookup(ifname=network.bridge)


@pytest.mark.privileged
def test_restart_preserves_connectivity_with_warm_arp():
    from orchestrator.engine import Orchestrator
    from orchestrator.topology import load_topology

    path = ROOT / "topologies/examples/3-node-ping.yaml"
    topo = load_topology(path)
    orch = Orchestrator()
    sid = str(uuid4())
    try:
        state = orch.provision(sid, topo, base_dir=path.parent)
        host = orch.runtime.get(state.nodes["h1"].container_id)
        argv = ["ping", "-c1", "-W2", "10.0.2.10"]
        before = orch.runtime.exec(host, argv)
        assert before.exit_code == 0, before.output
        router = state.nodes["r1"]
        old_pid, old_id = router.pid, router.container_id
        orch.node_action(sid, "r1", "restart", topology=topo, state=state)
        assert router.pid != old_pid and router.container_id == old_id
        after = orch.runtime.exec(host, argv)
        assert after.exit_code == 0, after.output
    finally:
        orch.teardown(sid)


@pytest.mark.privileged
def test_three_node_ping_end_to_end():
    from orchestrator.engine import Orchestrator
    from orchestrator.topology import load_topology

    path = ROOT / "topologies/examples/3-node-ping.yaml"
    topo = load_topology(path)
    orch = Orchestrator()
    sid = "e2e00001-0000-0000-0000-000000000000"
    try:
        state = orch.provision(sid, topo, base_dir=path.parent)
        assert state.provision_seconds < 30
        h1 = orch.runtime.client.containers.get(state.nodes["h1"].container_name)
        res = orch.runtime.exec(h1, "ping -c 3 -W 1 10.0.2.10")
        assert res.exit_code == 0, res.output
    finally:
        orch.teardown(sid)
    managed = orch.net.list_managed()
    assert not [b for b in managed["bridges"] if b.startswith("cbe2e000")]


@pytest.mark.privileged
def test_provision_never_forks_and_keeps_host_netns(monkeypatch):
    """Thao tác netns chạy trong ThreadPoolExecutor -> cấm fork (deadlock trong worker đa luồng).

    pyroute2 0.9 `IPRoute(netns=...)` gọi os.fork(); driver phải setns theo thread thay vì vậy,
    và thread gọi provision phải ở nguyên host netns sau đó.
    """
    import os

    from orchestrator.engine import Orchestrator
    from orchestrator.topology import load_topology

    def _no_fork():
        raise AssertionError("os.fork() bị gọi trong lúc provision")

    host_ns = os.stat("/proc/thread-self/ns/net").st_ino
    path = ROOT / "topologies/examples/3-node-ping.yaml"
    topo = load_topology(path)
    orch = Orchestrator()
    sid = "e2e00004-0000-0000-0000-000000000000"
    try:
        monkeypatch.setattr(os, "fork", _no_fork)
        state = orch.provision(sid, topo, base_dir=path.parent)
        monkeypatch.undo()
        assert os.stat("/proc/thread-self/ns/net").st_ino == host_ns
        h1 = orch.runtime.client.containers.get(state.nodes["h1"].container_name)
        res = orch.runtime.exec(h1, "ping -c 2 -W 1 10.0.2.10")
        assert res.exit_code == 0, res.output
    finally:
        monkeypatch.undo()
        orch.teardown(sid)


@pytest.mark.privileged
def test_teardown_leaves_nothing():
    """Step 3: 0 tài nguyên mồ côi sau teardown (container, veth, bridge, rule iptables)."""
    from orchestrator.engine import Orchestrator
    from orchestrator.network import firewall
    from orchestrator.topology import load_topology

    path = ROOT / "topologies/examples/3-node-ping.yaml"
    topo = load_topology(path)
    orch = Orchestrator()
    sid = "e2e00003-0000-0000-0000-000000000000"
    orch.provision(sid, topo, base_dir=path.parent)
    orch.teardown(sid)
    managed = orch.net.list_managed()
    assert not [n for n in managed["bridges"] + managed["veths"] if "e2e000" in n]
    assert not orch.runtime.list_managed(sid)
    assert not [b for b in firewall.list_allowed_bridges() if b.startswith("cbe2e000")]


IDS_LAB = """
apiVersion: cyberrange.io/v1
kind: Lab
metadata: {name: ids-mirror, title: IDS mirror}
networks:
  - {name: lan, subnet: 10.0.9.0/24}
nodes:
  - {name: h1, kind: host, image: cyberrange/host:latest,
     interfaces: [{name: eth1, network: lan, ip: 10.0.9.10/24}]}
  - {name: h2, kind: host, image: cyberrange/host:latest,
     interfaces: [{name: eth1, network: lan, ip: 10.0.9.20/24}]}
  - {name: ids, kind: ids, image: cyberrange/ids:latest, student_access: false,
     interfaces: [{name: eth1, network: lan}]}
monitoring:
  ids: {node: ids, networks: [lan]}
"""


@pytest.mark.privileged
@pytest.mark.parametrize("mode", ["tc", "u32", "hub"])
def test_ids_receives_unicast_between_other_nodes(mode):
    """A19 (#92): tc matchall, tc u32 (kernel WSL2 5.15 thiếu matchall) và chế độ dự phòng hub đều
    đưa traffic unicast h1 -> h2 tới IDS.

    Hub: bridge ageing_time=0 nên không học MAC -> frame unicast vẫn flood tới port của IDS.
    """
    from orchestrator.engine import Orchestrator
    from orchestrator.network.linux_bridge import LinuxBridgeDriver
    from orchestrator.topology import parse_topology

    net = LinuxBridgeDriver(ids_mirror="hub" if mode == "hub" else "tc")
    if mode == "u32":
        net._tc_classifier = "u32"  # như sau khi thử matchall thất bại
    orch = Orchestrator(network=net)
    sid = f"e2e09{'123'[['tc', 'u32', 'hub'].index(mode)]}00-0000-0000-0000-000000000000"

    def rx(container) -> int:
        res = orch.runtime.exec(container, "cat /sys/class/net/eth1/statistics/rx_packets")
        assert res.exit_code == 0, res.output
        return int(res.output.strip())

    try:
        state = orch.provision(sid, parse_topology(IDS_LAB), base_dir=ROOT)
        h1 = orch.runtime.get(state.nodes["h1"].container_id)
        ids = orch.runtime.get(state.nodes["ids"].container_id)
        warm = orch.runtime.exec(h1, "ping -c 2 -W 2 10.0.9.20")  # ARP + bridge học MAC (nếu có)
        assert warm.exit_code == 0, warm.output
        before = rx(ids)
        res = orch.runtime.exec(h1, "ping -c 20 -i 0.2 -W 2 10.0.9.20")
        assert res.exit_code == 0, res.output
        # 20 echo request + 20 echo reply, đều là unicast giữa h1 và h2
        assert rx(ids) - before >= 40
        if mode != "hub":
            assert net._tc_classifier == ("u32" if mode == "u32" else "matchall")
    finally:
        orch.teardown(sid)
