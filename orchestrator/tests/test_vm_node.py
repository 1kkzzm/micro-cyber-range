"""Node VM nhẹ (issue #91 / A18): schema, validator và tham số tạo container (không cần Docker)."""

import json
from pathlib import Path

import pytest

from orchestrator.exceptions import TopologyValidationError
from orchestrator.runtime import docker_runtime
from orchestrator.runtime.docker_runtime import DockerRuntime, memory_to_bytes
from orchestrator.topology import load_topology, parse_topology
from orchestrator.topology.schema import Node, NodeKind, Resources, VmSpec

ROOT = Path(__file__).resolve().parents[2]
VM_EXAMPLE = ROOT / "topologies/examples/vm-node.yaml"
SID = "1a2b3c4d-0000-0000-0000-000000000000"

BASE = """
apiVersion: cyberrange.io/v1
kind: Lab
metadata: {name: t1, title: T}
networks: [{name: n1, subnet: 10.0.0.0/24}]
nodes:
  - name: vm1
    kind: vm
    image: cyberrange/vm:latest
    interfaces: [{name: eth1, network: n1, ip: 10.0.0.20/24}]
    routes: [{dst: default, via: 10.0.0.1}]
"""


def _runtime(kvm: bool) -> DockerRuntime:
    rt = DockerRuntime.__new__(DockerRuntime)  # bỏ qua __init__ (không cần Docker daemon)
    rt._seccomp_json = None
    rt.apparmor_profile = None
    rt.vm_kvm = kvm
    return rt


# --------------------------------------------------------------------------- #
# Schema + validator
# --------------------------------------------------------------------------- #
def test_vm_example_topology_is_valid():
    topo = load_topology(VM_EXAMPLE)
    vm = topo.node("vm1")
    assert vm.kind == NodeKind.VM
    assert vm.vm == VmSpec(memory="128m", vcpus=1)


@pytest.mark.parametrize("mem", ["1g", "513m", "32m", "abc"])
def test_vm_memory_bounds(mem):
    with pytest.raises(ValueError):
        VmSpec(memory=mem)


def test_vm_vcpus_bounds():
    with pytest.raises(ValueError):
        VmSpec(vcpus=3)


def test_vm_block_only_for_vm_kind():
    bad = BASE.replace("kind: vm", "kind: host") + "    vm: {memory: 128m}\n"
    with pytest.raises(TopologyValidationError) as e:
        parse_topology(bad)
    assert any("chỉ dùng cho kind=vm" in m for m in e.value.errors)


def test_vm_rejects_exec_and_files():
    bad = BASE + '    exec: ["echo hi"]\n'
    with pytest.raises(TopologyValidationError) as e:
        parse_topology(bad)
    assert any("không hỗ trợ files/exec" in m for m in e.value.errors)


def test_vm_rejects_check_challenge():
    bad = (
        BASE
        + """
challenges:
  - key: c1
    title: C
    points: 10
    type: check
    check: {kind: ping, from: vm1, target: 10.0.0.1}
"""
    )
    with pytest.raises(TopologyValidationError) as e:
        parse_topology(bad)
    assert any("là VM" in m for m in e.value.errors)


# --------------------------------------------------------------------------- #
# Runtime: tham số tạo container cho kind=vm
# --------------------------------------------------------------------------- #
def test_vm_create_kwargs_with_kvm():
    node = parse_topology(BASE).node("vm1")
    kw = _runtime(kvm=True).build_create_kwargs(SID, node, Resources(memory="64m"), {})

    assert kw["cap_add"] == ["NET_ADMIN"]
    assert kw["devices"] == ["/dev/net/tun:/dev/net/tun:rwm", "/dev/kvm:/dev/kvm:rwm"]
    # RAM container = guest (mặc định 256m) + overhead QEMU, lớn hơn resources.memory (64m)
    assert kw["mem_limit"] == memory_to_bytes("256m") + memory_to_bytes("128m")
    assert kw["memswap_limit"] == kw["mem_limit"]
    assert kw["sysctls"]["net.ipv6.conf.default.disable_ipv6"] == "1"
    env = kw["environment"]
    assert env["CR_VM_ACCEL"] == "kvm"
    assert env["CR_VM_MEMORY"] == "256M" and env["CR_VM_VCPUS"] == "1"
    assert json.loads(env["CR_VM_NET"]) == {
        "interfaces": [{"name": "eth1", "ip": "10.0.0.20/24"}],
        "routes": [{"dst": "default", "via": "10.0.0.1"}],
    }


def test_vm_create_kwargs_without_kvm_falls_back_to_tcg():
    node = parse_topology(BASE).node("vm1")
    kw = _runtime(kvm=False).build_create_kwargs(SID, node, Resources(memory="1g"), {})
    assert kw["devices"] == ["/dev/net/tun:/dev/net/tun:rwm"]
    assert kw["environment"]["CR_VM_ACCEL"] == "tcg"
    assert kw["mem_limit"] == memory_to_bytes("1g")  # resources lớn hơn thì giữ resources


def test_non_vm_nodes_get_no_devices():
    node = Node(name="h1", kind=NodeKind.HOST, image="cyberrange/host")
    kw = _runtime(kvm=True).build_create_kwargs(SID, node, Resources(), {})
    assert kw["devices"] == []
    assert "CR_VM_NET" not in kw["environment"]


def test_resolve_kvm(monkeypatch):
    monkeypatch.setenv("ORCH_VM_KVM", "1")
    assert docker_runtime.resolve_kvm() is True
    monkeypatch.setenv("ORCH_VM_KVM", "0")
    assert docker_runtime.resolve_kvm() is False
    assert docker_runtime.resolve_kvm(True) is True  # tham số tường minh thắng env
    monkeypatch.delenv("ORCH_VM_KVM")
    monkeypatch.setattr(docker_runtime.Path, "exists", lambda self: self.as_posix() == "/dev/kvm")
    assert docker_runtime.resolve_kvm() is True
