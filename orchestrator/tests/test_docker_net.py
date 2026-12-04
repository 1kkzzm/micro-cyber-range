"""Unit test DockerNetworkDriver (issue #90) bằng fake Docker client — không cần daemon.

Hành vi Docker mà fake mô phỏng đã được kiểm chứng trên Docker 29.1 (xem docstring
network/docker_net.py): subnet chồng lấn bị từ chối, container network_mode=none phải
`disconnect none` trước khi `connect`, interface đặt tên qua driver-opt ifname.
"""

from __future__ import annotations

import ipaddress
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from docker.errors import APIError, NotFound

from orchestrator import naming
from orchestrator.engine import Orchestrator
from orchestrator.exceptions import NetworkError
from orchestrator.network import driver_name_from_env, get_driver
from orchestrator.network.docker_net import IFNAME_OPT, LABEL_SEGMENT, DockerNetworkDriver
from orchestrator.topology import load_topology

ROOT = Path(__file__).resolve().parents[2]
THREE_NODE = ROOT / "topologies/examples/3-node-ping.yaml"
SID = "abcdef12-0000-0000-0000-000000000000"


# --------------------------------------------------------------------------- #
# Fake Docker client
# --------------------------------------------------------------------------- #
@dataclass
class ExecRes:
    exit_code: int
    output: bytes = b""


@dataclass
class FakeCtr:
    id: str
    name: str
    client: FakeClient
    labels: dict = field(default_factory=dict)
    execs: list = field(default_factory=list)
    exec_exit: int = 0

    @property
    def attrs(self):
        nets = {n.name: {} for n in self.client._nets.values() if self.id in n.endpoints}
        if self.id in self.client._none:
            nets["none"] = {}
        return {"NetworkSettings": {"Networks": nets}}

    def exec_run(self, argv, privileged=False, user=""):
        self.execs.append({"argv": list(argv), "privileged": privileged, "user": user})
        return ExecRes(self.exec_exit, b"RTNETLINK answers: boom" if self.exec_exit else b"")


class FakeNetwork:
    def __init__(self, client, name, driver, internal, ipam, options, labels):
        self.client = client
        self.id = f"netid-{name}"
        self.name = name
        self.driver = driver
        self.internal = internal
        self.options = options
        self.endpoints: dict[str, dict] = {}  # container id -> {ip, ifname}
        # Daemon bỏ các trường null của IPAMPool (docker-py gửi Gateway=None khi không chỉ định).
        cfg = [{k: v for k, v in c.items() if v is not None} for c in ipam["Config"]]
        self.attrs = {"IPAM": {"Config": cfg}, "Labels": dict(labels or {}), "Containers": {}}

    def reload(self):
        self.attrs["Containers"] = {cid: {} for cid in self.endpoints}

    def connect(self, container, ipv4_address=None, driver_opt=None):
        if container in self.client._none:
            raise APIError(
                "container cannot be connected to multiple networks with one of the networks "
                "in private (none) mode"
            )
        if ipv4_address and any(e["ip"] == ipv4_address for e in self.endpoints.values()):
            raise APIError("Address already in use")
        self.endpoints[container] = {
            "ip": ipv4_address,
            "ifname": (driver_opt or {}).get(IFNAME_OPT),
        }

    def remove(self):
        if self.endpoints:
            raise APIError(f"network {self.name} has active endpoints")
        del self.client._nets[self.name]


class _Networks:
    def __init__(self, client):
        self.c = client

    def get(self, name):
        if name not in self.c._nets:
            raise NotFound(f"network {name} not found")
        return self.c._nets[name]

    def create(self, name, driver=None, internal=False, ipam=None, options=None, labels=None):
        if name in self.c._nets:
            raise APIError(f"network with name {name} already exists")
        want = ipaddress.ip_network(ipam["Config"][0]["Subnet"])
        for n in self.c._nets.values():
            other = ipaddress.ip_network(n.attrs["IPAM"]["Config"][0]["Subnet"])
            if want.overlaps(other):
                raise APIError(
                    "invalid pool request: Pool overlaps with other one on this address space"
                )
        net = FakeNetwork(self.c, name, driver, internal, ipam, options, labels)
        self.c._nets[name] = net
        self.c.created.append(net)
        return net

    def list(self, filters=None):
        nets = list(self.c._nets.values())
        for lb in (filters or {}).get("label", []):
            k, v = lb.split("=", 1)
            nets = [n for n in nets if n.attrs["Labels"].get(k) == v]
        return nets


class _Containers:
    def __init__(self, client):
        self.c = client

    def get(self, cid):
        for ctr in self.c._ctrs.values():
            if cid in (ctr.id, ctr.name):
                return ctr
        raise NotFound(cid)


class _Api:
    def __init__(self, client):
        self.c = client

    def disconnect_container_from_network(self, container, net_id, force=False):
        self.c.disconnects.append((container, net_id, force))
        if net_id == "none":
            self.c._none.discard(container)
            return
        for n in self.c._nets.values():
            if n.id == net_id:
                n.endpoints.pop(container, None)


class FakeClient:
    def __init__(self, version="29.1.3"):
        self._version = version
        self._nets: dict[str, FakeNetwork] = {}
        self._ctrs: dict[str, FakeCtr] = {}
        self._none: set[str] = set()  # container id còn ở network `none`
        self.created: list[FakeNetwork] = []
        self.disconnects: list[tuple] = []
        self.networks = _Networks(self)
        self.containers = _Containers(self)
        self.api = _Api(self)

    def version(self):
        return {"Version": self._version}

    def add_container(self, name, labels=None) -> FakeCtr:
        ctr = FakeCtr(id=f"id-{name}", name=name, client=self, labels=labels or {})
        self._ctrs[ctr.id] = ctr
        self._none.add(ctr.id)  # DockerRuntime tạo mọi node với network_mode="none"
        return ctr


@pytest.fixture
def client():
    return FakeClient()


@pytest.fixture
def drv(client):
    return DockerNetworkDriver(client=client, docker_driver="macvlan")


def _attach(drv, ctr, bridge="cbabcdef00", ifname="eth1", ip="10.0.1.10/24"):
    drv.attach(
        bridge=bridge,
        container_pid=1234,
        host_ifname="cvabcdef000",
        container_ifname=ifname,
        ip_cidr=ip,
        container=ctr.id,
    )


# --------------------------------------------------------------------------- #
# Chọn driver
# --------------------------------------------------------------------------- #
def test_driver_name_from_env(monkeypatch):
    monkeypatch.delenv("CR_NETWORK_DRIVER", raising=False)
    monkeypatch.delenv("ORCH_NETWORK_DRIVER", raising=False)
    assert driver_name_from_env() == "linux-bridge"
    monkeypatch.setenv("ORCH_NETWORK_DRIVER", "docker")
    assert driver_name_from_env() == "docker"  # tên cũ vẫn chạy
    monkeypatch.setenv("CR_NETWORK_DRIVER", "linux-bridge")
    assert driver_name_from_env() == "linux-bridge"  # CR_ (tên trong .env) thắng


def test_get_driver_docker(monkeypatch, client):
    import docker

    monkeypatch.setattr(docker, "from_env", lambda: client)
    assert isinstance(get_driver("docker"), DockerNetworkDriver)


def test_invalid_docker_backend(client):
    with pytest.raises(ValueError, match="CR_DOCKER_NET_DRIVER"):
        DockerNetworkDriver(client=client, docker_driver="overlay")


# --------------------------------------------------------------------------- #
# Segment
# --------------------------------------------------------------------------- #
def test_create_segment_is_internal_macvlan_without_gateway(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    net = client._nets["cbabcdef00"]
    assert net.driver == "macvlan" and net.internal is True
    assert net.options == {}
    # Không có Gateway: network internal không giữ chỗ -> .1 của router gán được.
    assert net.attrs["IPAM"]["Config"] == [{"Subnet": "10.0.1.0/24"}]
    assert net.attrs["Labels"] == {
        naming.LABEL_MANAGED: "true",
        naming.LABEL_SANDBOX: SID,
        LABEL_SEGMENT: "cbabcdef00",
    }


def test_bridge_backend_inhibits_host_ip_and_avoids_cb_name(client):
    drv = DockerNetworkDriver(client=client, docker_driver="bridge")
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    opts = client._nets["cbabcdef00"].options
    assert opts == {"com.docker.network.bridge.inhibit_ipv4": "true"}
    assert "com.docker.network.bridge.name" not in opts  # tránh rule CR-FORWARD -i cb+ DROP


def test_create_segment_idempotent_and_conflict(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    assert len(client.created) == 1
    client._nets["cbabcdef00"].attrs["IPAM"]["Config"][0]["Subnet"] = "10.9.0.0/24"
    with pytest.raises(NetworkError, match="crange down"):
        drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)


def test_never_reuses_network_of_another_sandbox(drv):
    """Trùng sid6 (abcdef12... và abcdef99...) -> cùng tên network: không được dùng chung."""
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    with pytest.raises(NetworkError, match="đang thuộc sandbox"):
        drv.create_segment(
            "cbabcdef00", subnet="10.0.1.0/24", sandbox_id="abcdef99-0000-0000-0000-000000000000"
        )


def test_scoped_rollback_preserves_networks_and_endpoints(drv, client):
    orch = Orchestrator(runtime=FakeDockerRuntime(client), network=drv)
    topo = load_topology(THREE_NODE)
    orch.provision(SID, topo, base_dir=THREE_NODE.parent)
    first = client._nets["cbabcdef00"]
    before = dict(first.endpoints)
    other = "abcdef99-0000-0000-0000-000000000000"
    with pytest.raises(NetworkError, match="đang thuộc sandbox"):
        orch.provision(other, topo, base_dir=THREE_NODE.parent)
    assert client._nets["cbabcdef00"] is first and first.endpoints == before
    assert drv.list_managed(other)["bridges"] == []
    assert len(drv.list_managed(SID)["bridges"]) == 2


def test_unmanaged_network_cannot_be_adopted_or_removed(drv, client):
    net = client.networks.create("cbabcdef00", ipam={"Config": [{"Subnet": "10.0.0.0/24"}]})
    with pytest.raises(NetworkError):
        drv.create_segment(net.name, subnet="10.0.0.0/24", sandbox_id=SID)
    drv.create_segment(net.name, sandbox_id=SID)  # subnet deferred until attachment
    drv.delete_segment(net.name, sandbox_id=SID)
    assert client.networks.get(net.name) is net


def test_overlapping_subnet_explains_parallel_sandbox_limit(drv):
    other = "11111111-0000-0000-0000-000000000000"
    drv.create_segment("cb11111100", subnet="10.0.1.0/24", sandbox_id=other)
    with pytest.raises(NetworkError) as ei:
        drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    msg = str(ei.value)
    assert "cb11111100" in msg and other in msg
    assert "song song" in msg and "linux-bridge" in msg


def test_delete_segment_idempotent_and_force_disconnects(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    ctr = client.add_container("cr-abcdef-h1")
    _attach(drv, ctr)
    drv.delete_segment("cbabcdef00")  # còn endpoint -> gỡ cưỡng bức rồi mới rm
    assert "cbabcdef00" not in client._nets
    assert (ctr.id, "netid-cbabcdef00", True) in client.disconnects
    drv.delete_segment("cbabcdef00")  # gọi lại không lỗi


def test_list_managed_only_cyberrange_networks(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    client.networks.create("cbother", ipam={"Config": [{"Subnet": "10.5.0.0/24"}]}, labels={})
    client.networks.create(
        "foo", ipam={"Config": [{"Subnet": "10.6.0.0/24"}]}, labels={naming.LABEL_MANAGED: "true"}
    )
    assert drv.list_managed() == {"bridges": ["cbabcdef00"], "veths": []}


# --------------------------------------------------------------------------- #
# attach
# --------------------------------------------------------------------------- #
def test_attach_leaves_none_then_connects_with_ip_and_ifname(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    drv.create_segment("cbabcdef01", subnet="10.0.2.0/24", sandbox_id=SID)
    r1 = client.add_container("cr-abcdef-r1")
    _attach(drv, r1, "cbabcdef00", "eth1", "10.0.1.1/24")
    _attach(drv, r1, "cbabcdef01", "eth2", "10.0.2.1/24")

    assert client.disconnects == [(r1.id, "none", False)]  # chỉ rời `none` một lần
    assert client._nets["cbabcdef00"].endpoints[r1.id] == {"ip": "10.0.1.1", "ifname": "eth1"}
    assert client._nets["cbabcdef01"].endpoints[r1.id] == {"ip": "10.0.2.1", "ifname": "eth2"}
    assert r1.execs == []  # có IP -> không cần exec gì


def test_attach_without_ip_flushes_docker_assigned_address(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    h = client.add_container("cr-abcdef-h1")
    _attach(drv, h, ip=None)
    assert h.execs == [
        {"argv": ["ip", "-4", "addr", "flush", "dev", "eth1"], "privileged": True, "user": "0"}
    ]


def test_attach_rejects_ids_container_missing_and_wrong_prefix(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    h = client.add_container("cr-abcdef-h1")
    with pytest.raises(NetworkError, match="IDS"):
        _attach(drv, h, bridge=None)
    with pytest.raises(NetworkError, match="container"):
        drv.attach(
            bridge="cbabcdef00",
            container_pid=1,
            host_ifname="cvabcdef000",
            container_ifname="eth1",
            ip_cidr="10.0.1.10/24",
        )
    with pytest.raises(NetworkError, match="không khớp subnet"):
        _attach(drv, h, ip="10.0.1.10/16")


def test_attach_duplicate_ip_has_hint(drv, client):
    drv.create_segment("cbabcdef00", subnet="10.0.1.0/24", sandbox_id=SID)
    _attach(drv, client.add_container("cr-abcdef-h1"), ip="10.0.1.10/24")
    with pytest.raises(NetworkError, match="đã bị chiếm"):
        _attach(drv, client.add_container("cr-abcdef-h2"), ip="10.0.1.10/24")


def test_segment_without_subnet_is_created_on_first_attach(drv, client):
    drv.create_segment("cbabcdef00", subnet=None, sandbox_id=SID)
    assert client.created == []
    assert drv.list_managed()["bridges"] == ["cbabcdef00"]  # teardown vẫn thấy để dọn
    h = client.add_container("cr-abcdef-h1")
    with pytest.raises(NetworkError, match="subnet"):
        _attach(drv, h, ip=None)
    _attach(drv, h, ip="10.0.7.5/24")
    net = client._nets["cbabcdef00"]
    assert net.attrs["IPAM"]["Config"] == [{"Subnet": "10.0.7.0/24"}]
    assert net.attrs["Labels"][naming.LABEL_SANDBOX] == SID


# --------------------------------------------------------------------------- #
# Route / mirror
# --------------------------------------------------------------------------- #
def test_add_route_uses_privileged_exec(drv, client):
    h = client.add_container("cr-abcdef-h1")
    drv.add_route(container_pid=1, dst="default", via="10.0.1.1", container=h.id)
    drv.add_route(container_pid=1, dst="10.0.9.7/24", via="10.0.1.1", container=h.id)
    assert [e["argv"] for e in h.execs] == [
        ["ip", "route", "replace", "default", "via", "10.0.1.1"],
        ["ip", "route", "replace", "10.0.9.0/24", "via", "10.0.1.1"],
    ]
    assert all(e["privileged"] and e["user"] == "0" for e in h.execs)


def test_add_route_failure_raises(drv, client):
    h = client.add_container("cr-abcdef-h1")
    h.exec_exit = 2
    with pytest.raises(NetworkError, match="boom"):
        drv.add_route(container_pid=1, dst="default", via="10.0.1.1", container=h.id)


def test_mirror_to_is_a_clear_error(drv):
    with pytest.raises(NetworkError, match="IDS"):
        drv.mirror_to(source_ifnames=["cvabcdef000"], target_ifname="cvabcdef061")


# --------------------------------------------------------------------------- #
# Engine + DockerNetworkDriver (fake client) end-to-end
# --------------------------------------------------------------------------- #
class FakeDockerRuntime:
    """Runtime tối thiểu: tạo container trong FakeClient như DockerRuntime(network_mode=none)."""

    def __init__(self, client):
        self.client = client
        self._lock = threading.Lock()
        self._pid = 1000

    def create_and_start(self, sandbox_id, node, resources, extra_env):
        with self._lock:
            self._pid += 1
            ctr = self.client.add_container(
                naming.container_name(sandbox_id, node.name), naming.labels(sandbox_id, node.name)
            )
            return ctr, self._pid

    def remove_sandbox_containers(self, sandbox_id):
        out = []
        for cid, ctr in list(self.client._ctrs.items()):
            if ctr.labels.get(naming.LABEL_SANDBOX) == sandbox_id:
                for n in self.client._nets.values():
                    n.endpoints.pop(cid, None)
                del self.client._ctrs[cid]
                out.append(ctr.name)
        return out

    def list_managed(self, sandbox_id=None):
        return list(self.client._ctrs.values())


def test_engine_provision_and_teardown_with_docker_driver(client):
    orch = Orchestrator(runtime=FakeDockerRuntime(client), network=DockerNetworkDriver(client))
    state = orch.provision(SID, load_topology(THREE_NODE), base_dir=THREE_NODE.parent)

    lan1, lan2 = client._nets["cbabcdef00"], client._nets["cbabcdef01"]
    assert lan1.attrs["IPAM"]["Config"] == [{"Subnet": "10.0.1.0/24"}]
    r1 = state.nodes["r1"].container_id
    assert lan1.endpoints[r1] == {"ip": "10.0.1.1", "ifname": "eth1"}
    assert lan2.endpoints[r1] == {"ip": "10.0.2.1", "ifname": "eth2"}
    h1 = client.containers.get(state.nodes["h1"].container_id)
    assert [e["argv"] for e in h1.execs] == [
        ["ip", "route", "replace", "default", "via", "10.0.1.1"]
    ]
    assert state.networks["lan2"].members == ["r1:eth2", "h2:eth1"]

    # Sandbox thứ 2 cùng topology: subnet trùng -> lỗi rõ ràng + rollback sạch phần của nó.
    sid2 = "22222222-0000-0000-0000-000000000000"
    with pytest.raises(NetworkError, match="song song"):
        orch.provision(sid2, load_topology(THREE_NODE), base_dir=THREE_NODE.parent)
    assert set(client._nets) == {"cbabcdef00", "cbabcdef01"}

    orch.teardown(SID)
    assert client._nets == {} and client._ctrs == {}
    orch.teardown(SID)  # idempotent
