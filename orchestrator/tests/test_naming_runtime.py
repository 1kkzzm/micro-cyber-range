import pytest

from orchestrator import naming
from orchestrator.runtime.docker_runtime import DockerRuntime, memory_to_bytes
from orchestrator.topology.schema import Node, NodeKind, Resources

SID = "1a2b3c4d-0000-0000-0000-000000000000"


def test_names_fit_ifnamsiz():
    assert naming.bridge_name(SID, 255) == "cb1a2b3cff"
    assert naming.veth_host_name(SID, 9, 15) == "cv1a2b3c09f"
    assert len(naming.veth_host_name(SID, 255, 15)) <= 15


def test_index_out_of_range():
    with pytest.raises(ValueError):
        naming.veth_host_name(SID, 0, 16)


def test_memory_to_bytes():
    assert memory_to_bytes("128m") == 128 * 1024**2
    assert memory_to_bytes("1g") == 1024**3


def test_create_kwargs_are_hardened():
    rt = DockerRuntime.__new__(DockerRuntime)  # bỏ qua __init__ (không cần Docker daemon)
    rt.seccomp_profile = None
    node = Node(name="r1", kind=NodeKind.ROUTER, image="cyberrange/router")
    kw = rt.build_create_kwargs(SID, node, Resources(cpus=0.5, memory="128m"), {})
    assert kw["network_mode"] == "none"
    assert kw["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in kw["security_opt"]
    assert kw["nano_cpus"] == 500_000_000
    assert kw["labels"][naming.LABEL_SANDBOX] == SID
    assert kw["sysctls"]["net.ipv4.ip_forward"] == "1"
