"""Unit test cho engine bằng fake runtime + fake network driver (không cần root/Docker).

Mục tiêu: kiểm tra LOGIC điều phối của phần NET (thứ tự bước, tên tài nguyên, IDS không
gắn bridge, rollback, teardown/cleanup theo prefix, post-exec) — phần kernel thật được
test ở test_engine_privileged.py trên máy Linux.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from orchestrator import naming
from orchestrator.engine import Orchestrator
from orchestrator.exceptions import AppArmorUnavailable, ProvisionError, TeardownError
from orchestrator.network.base import NetworkDriver
from orchestrator.runtime.docker_runtime import DockerRuntime, ExecResult
from orchestrator.state import SandboxState
from orchestrator.topology import load_topology, parse_topology

ROOT = Path(__file__).resolve().parents[2]
SID = "abcdef12-0000-0000-0000-000000000000"
THREE_NODE = ROOT / "topologies/examples/3-node-ping.yaml"
OSPF_IDS = ROOT / "topologies/scenario-02-ospf-ids/topology.yaml"
VM_NODE = ROOT / "topologies/examples/vm-node.yaml"


# --------------------------------------------------------------------------- #
# Fakes
# --------------------------------------------------------------------------- #
@dataclass
class FakeContainer:
    id: str
    name: str
    labels: dict
    execs: list = field(default_factory=list)
    removed: bool = False

    def remove(self, force=False, v=False):
        self.removed = True


class FakeRuntime:
    def __init__(self, fail_on: str | None = None, exec_exit: int = 0):
        self.containers: dict[str, FakeContainer] = {}
        self.fail_on = fail_on
        self.exec_exit = exec_exit
        self._lock = threading.Lock()
        self._pid = 1000

    def require_apparmor(self):
        pass

    def create_and_start(self, sandbox_id, node, resources, extra_env):
        if node.name == self.fail_on:
            raise RuntimeError(f"boom {node.name}")
        name = naming.container_name(sandbox_id, node.name)
        with self._lock:
            self._pid += 1
            c = FakeContainer(
                id=f"id-{name}", name=name, labels=naming.labels(sandbox_id, node.name)
            )
            self.containers[c.id] = c
            return c, self._pid

    def get(self, cid):
        return self.containers[cid]

    def exec(self, container, cmd, user=None, timeout=None):
        container.execs.append(cmd)
        return ExecResult(exit_code=self.exec_exit, output="")

    def list_managed(self, sandbox_id=None):
        return [c for c in self.containers.values() if not c.removed]

    def remove_sandbox_containers(self, sandbox_id):
        out = []
        for c in self.containers.values():
            if c.labels[naming.LABEL_SANDBOX] == sandbox_id and not c.removed:
                c.removed = True
                out.append(c.name)
        return out


class FakeNet(NetworkDriver):
    manage_firewall = False

    def __init__(self):
        self.bridges: set[str] = set()
        self.links: dict[str, dict] = {}
        self.routes: list[tuple] = []
        self._lock = threading.Lock()

    def create_segment(self, bridge, *, subnet=None, sandbox_id=None):
        self.bridges.add(bridge)

    def attach(
        self, *, bridge, container_pid, host_ifname, container_ifname, ip_cidr, container=None
    ):
        assert len(host_ifname) <= 15
        if bridge is not None:
            assert bridge in self.bridges
        with self._lock:
            self.links[host_ifname] = {
                "bridge": bridge,
                "pid": container_pid,
                "ifname": container_ifname,
                "ip": ip_cidr,
            }

    def add_route(self, *, container_pid, dst, via, container=None):
        self.routes.append((container_pid, dst, via))

    def mirror_to(self, *, source_ifnames, target_ifname):
        raise AssertionError("mirror thuộc role D, không được gọi ở đây")

    def delete_segment(self, bridge):
        self.bridges.discard(bridge)

    def delete_link(self, host_ifname):
        self.links.pop(host_ifname, None)

    def list_managed(self):
        return {"bridges": sorted(self.bridges), "veths": sorted(self.links)}


def make(fail_on=None, exec_exit=0):
    rt, net = FakeRuntime(fail_on=fail_on, exec_exit=exec_exit), FakeNet()
    return Orchestrator(runtime=rt, network=net), rt, net


WITH_EXEC = """
apiVersion: cyberrange.io/v1
kind: Lab
metadata: {name: t1, title: T}
networks:
  - {name: n1, subnet: 10.0.0.0/24}
  - {name: n2, subnet: 10.0.1.0/24}
nodes:
  - name: r1
    kind: router
    image: x
    interfaces:
      - {name: eth1, network: n1, ip: 10.0.0.1/24}
      - {name: eth2, network: n2, ip: 10.0.1.1/24}
    exec: ["echo one", "echo two"]
  - name: h1
    kind: host
    image: x
    interfaces: [{name: eth1, network: n1, ip: 10.0.0.10/24}]
"""


# --------------------------------------------------------------------------- #
# Provision
# --------------------------------------------------------------------------- #
def test_provision_rejects_rootless_daemon_when_apparmor_is_configured():
    from unittest.mock import Mock

    docker = Mock()
    docker.info.return_value = {
        "SecurityOptions": ["name=seccomp,profile=builtin", "name=rootless"]
    }
    runtime = DockerRuntime(client=docker, apparmor_profile="cyberrange-node")
    network = FakeNet()
    orch = Orchestrator(runtime=runtime, network=network)
    with pytest.raises(AppArmorUnavailable, match="cyberrange-node"):
        orch.provision(SID, load_topology(THREE_NODE), base_dir=THREE_NODE.parent)
    assert not network.bridges
    docker.containers.run.assert_not_called()


def test_provision_three_node_wires_everything():
    orch, rt, net = make()
    events = []
    state = orch.provision(
        SID, load_topology(THREE_NODE), base_dir=THREE_NODE.parent, on_event=events.append
    )

    assert set(state.nodes) == {"h1", "r1", "h2"}
    assert net.bridges == {"cbabcdef00", "cbabcdef01"}
    # r1 là node index 1, có 2 interface -> cvabcdef010, cvabcdef011
    assert net.links["cvabcdef010"] == {
        "bridge": "cbabcdef00",
        "pid": state.nodes["r1"].pid,
        "ifname": "eth1",
        "ip": "10.0.1.1/24",
    }
    assert net.links["cvabcdef011"]["bridge"] == "cbabcdef01"
    assert state.nodes["r1"].interfaces == {"eth1": "cvabcdef010", "eth2": "cvabcdef011"}
    assert state.networks["lan1"].members == ["h1:eth1", "r1:eth1"]
    # default route của h1, h2 (dst giữ nguyên 'default' — driver tự đổi sang 0.0.0.0/0)
    assert (state.nodes["h1"].pid, "default", "10.0.1.1") in net.routes
    assert len(net.routes) == 2
    assert events[-1]["type"] == "provision.done"
    assert state.provision_seconds is not None


def test_vm_node_is_l2_only_in_container():
    """Node kind=vm (A18): ethN gắn bridge nhưng KHÔNG có IP, không có route trong netns container
    (IP/route nằm trong guest, truyền qua CR_VM_NET); node khác giữ nguyên IP/route."""
    orch, rt, net = make()
    topo = load_topology(VM_NODE)
    state = orch.provision(SID, topo, base_dir=VM_NODE.parent)

    vm_veth = state.nodes["vm1"].interfaces["eth1"]
    assert net.links[vm_veth]["bridge"] == state.networks["lan2"].bridge
    assert net.links[vm_veth]["ip"] is None
    assert "vm1:eth1" in state.networks["lan2"].members
    vm_pid = state.nodes["vm1"].pid
    assert all(pid != vm_pid for pid, _, _ in net.routes)
    assert (state.nodes["h1"].pid, "default", "10.0.1.1") in net.routes
    assert net.links[state.nodes["h1"].interfaces["eth1"]]["ip"] == "10.0.1.10/24"


def test_ids_interface_is_not_bridged():
    """_wire_interfaces: interface của node kind=ids nhận bridge=None (mirror do role D làm)."""
    orch, rt, net = make()
    topo = load_topology(OSPF_IDS)
    state = SandboxState(sandbox_id=SID)
    orch._create_networks(SID, topo, state, lambda e: None)
    orch._create_nodes(SID, topo, state, lambda e: None)
    orch._wire_interfaces(SID, topo, state, lambda e: None)

    ids_veth = state.nodes["ids"].interfaces["eth1"]
    assert net.links[ids_veth]["bridge"] is None
    assert "ids:eth1" not in state.networks["lan-b"].members
    assert state.networks["lan-b"].members == ["r3:eth3", "srv1:eth1"]


def test_post_exec_runs_in_order():
    orch, rt, net = make()
    state = orch.provision(SID, parse_topology(WITH_EXEC), base_dir=ROOT)
    r1 = rt.get(state.nodes["r1"].container_id)
    assert r1.execs == ["echo one", "echo two"]
    assert rt.get(state.nodes["h1"].container_id).execs == []


def test_post_exec_failure_rolls_back():
    orch, rt, net = make(exec_exit=1)
    with pytest.raises(ProvisionError, match="echo one"):
        orch.provision(SID, parse_topology(WITH_EXEC), base_dir=ROOT)
    assert all(c.removed for c in rt.containers.values())
    assert net.bridges == set() and net.links == {}


def test_failed_node_triggers_rollback():
    orch, rt, net = make(fail_on="r1")
    events = []
    with pytest.raises(ProvisionError, match="boom r1"):
        orch.provision(
            SID, load_topology(THREE_NODE), base_dir=THREE_NODE.parent, on_event=events.append
        )
    assert {"type": "provision.failed", "sandbox_id": SID} in events
    assert all(c.removed for c in rt.containers.values())
    assert net.bridges == set()


# --------------------------------------------------------------------------- #
# Teardown / cleanup
# --------------------------------------------------------------------------- #
def test_teardown_only_touches_own_prefix():
    orch, rt, net = make()
    net.bridges |= {"cb99999900", "cbabcdef00"}
    net.links.update({"cv999999001": {}, "cvabcdef001": {}, "cvabcdef061": {}})

    orch.teardown(SID)
    assert net.bridges == {"cb99999900"}
    assert set(net.links) == {"cv999999001"}
    orch.teardown(SID)  # idempotent: gọi lại không lỗi


def test_teardown_collects_errors():
    orch, rt, net = make()
    net.bridges.add("cbabcdef00")

    def broken(_):
        raise OSError("EBUSY")

    net.delete_segment = broken
    with pytest.raises(TeardownError, match="cbabcdef00"):
        orch.teardown(SID)


def test_cleanup_orphans_keeps_active():
    orch, rt, net = make()
    topo = load_topology(THREE_NODE)
    keep_id = "11111111-0000-0000-0000-000000000000"
    orch.provision(keep_id, topo, base_dir=THREE_NODE.parent)
    orch.provision(SID, topo, base_dir=THREE_NODE.parent)

    removed = orch.cleanup_orphans(keep=[keep_id])
    assert all(b.startswith("cbabcdef") for b in removed["bridges"])
    assert all(v.startswith("cvabcdef") for v in removed["veths"])
    assert len(removed["containers"]) == 3
    assert {b[:8] for b in net.bridges} == {"cb111111"}


@pytest.mark.parametrize("autostart", [True, False])
def test_defensive_assets_flags_and_mirror(tmp_path, monkeypatch, autostart):
    topo = load_topology(OSPF_IDS)
    topo.traffic[0].autostart = autostart
    engine, runtime, net = make()
    written = {}
    mirrors = []
    monkeypatch.setattr(
        runtime,
        "put_file",
        lambda node, path, data, mode: written.update({(node.name, path): (data, mode)}),
        raising=False,
    )
    monkeypatch.setattr(net, "mirror_to", lambda **kwargs: mirrors.append(kwargs))
    flags = {challenge.key: "fixture-token" for challenge in topo.challenges if challenge.flag}
    state = engine.provision(SID, topo, base_dir=OSPF_IDS.parent, flags=flags)
    commands = runtime.get(state.nodes["h1"].container_id).execs
    assert sum(isinstance(cmd, list) and "h1-ping-srv" in cmd for cmd in commands) == int(autostart)
    assert (b"fixture-token", 0o644) in written.values()
    sensor = topo.monitoring.ids
    assert mirrors[0]["target_ifname"] == state.nodes[sensor.node].interfaces["eth1"]
    assert mirrors[0]["source_ifnames"]
    outside = tmp_path / "private"
    outside.write_text("private")
    root = tmp_path / "assets"
    root.mkdir()
    (root / "link").symlink_to(outside)
    mount = next(node.files[0] for node in topo.nodes if node.files)
    for src in ("link", "../private", str(outside)):
        mount.src = src
        with pytest.raises(ProvisionError):
            engine._copy_files_and_flags(topo, state, root, flags)
