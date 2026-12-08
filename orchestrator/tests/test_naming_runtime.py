import json
from pathlib import Path

import pytest

from orchestrator import naming
from orchestrator.runtime import docker_runtime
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
    rt._seccomp_json = None
    rt.apparmor_profile = None
    node = Node(name="r1", kind=NodeKind.ROUTER, image="cyberrange/router")
    kw = rt.build_create_kwargs(SID, node, Resources(cpus=0.5, memory="128m"), {})
    assert kw["network_mode"] == "none"
    assert kw["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in kw["security_opt"]
    assert kw["nano_cpus"] == 500_000_000
    assert kw["labels"][naming.LABEL_SANDBOX] == SID
    assert kw["sysctls"]["net.ipv4.ip_forward"] == "1"


def test_security_opt_includes_seccomp_and_apparmor():
    rt = DockerRuntime.__new__(DockerRuntime)
    rt._seccomp_json = '{"defaultAction": "SCMP_ACT_ERRNO"}'
    rt.apparmor_profile = "cyberrange-node"
    node = Node(name="h1", kind=NodeKind.HOST, image="cyberrange/host")
    opts = rt.build_create_kwargs(SID, node, Resources(), {})["security_opt"]
    assert opts[0] == "no-new-privileges:true"
    assert opts[1] == 'seccomp={"defaultAction": "SCMP_ACT_ERRNO"}'
    assert opts[2] == "apparmor=cyberrange-node"


def test_stock_offline_student_workstation_drops_root_and_network_capabilities():
    rt = DockerRuntime.__new__(DockerRuntime)
    rt._seccomp_json = None
    rt.apparmor_profile = None
    node = Node.model_validate(
        {
            "name": "workstation",
            "kind": "host",
            "image": "cyberrange/host:latest",
            "console": {"type": "shell", "user": "student"},
        }
    )
    offline = rt.build_create_kwargs(SID, node, Resources(), {})
    assert offline["user"] == "student"
    assert offline["cap_drop"] == ["ALL"] and offline["cap_add"] == []

    node = Node.model_validate(
        {**node.model_dump(), "interfaces": [{"name": "eth1", "network": "lan"}]}
    )
    networked = rt.build_create_kwargs(SID, node, Resources(), {})
    assert "user" not in networked
    assert networked["cap_add"] == ["NET_ADMIN", "NET_RAW"]


def test_resolve_seccomp(monkeypatch, tmp_path):
    f = tmp_path / "x.json"
    f.write_text("{}")
    monkeypatch.setenv("ORCH_SECCOMP_PROFILE", str(f))
    assert docker_runtime.resolve_seccomp() == f
    monkeypatch.setenv("ORCH_SECCOMP_PROFILE", "none")
    assert docker_runtime.resolve_seccomp() is None
    monkeypatch.delenv("ORCH_SECCOMP_PROFILE")
    # mặc định tìm được node.json trong repo
    assert docker_runtime.resolve_seccomp().name == "node.json"


def test_resolve_apparmor(monkeypatch):
    monkeypatch.setenv("ORCH_APPARMOR_PROFILE", "none")
    assert docker_runtime.resolve_apparmor() is None
    monkeypatch.setenv("ORCH_APPARMOR_PROFILE", "my-prof")
    assert docker_runtime.resolve_apparmor() == "my-prof"
    monkeypatch.delenv("ORCH_APPARMOR_PROFILE")
    monkeypatch.setattr(docker_runtime, "apparmor_loaded", lambda name: True)
    assert docker_runtime.resolve_apparmor() == "cyberrange-node"
    monkeypatch.setattr(docker_runtime, "apparmor_loaded", lambda name: False)
    assert docker_runtime.resolve_apparmor() is None


def test_node_seccomp_profile_blocks_escape_syscalls():
    """node.json (sinh bởi gen_node_profile.py) không cho phép syscall escape ở bất kỳ rule nào."""
    root = Path(__file__).resolve().parents[2]
    prof = json.loads((root / "deploy/security/seccomp/node.json").read_text(encoding="utf-8"))
    assert prof["defaultAction"] == "SCMP_ACT_ERRNO"
    allowed = {n for r in prof["syscalls"] if r["action"] == "SCMP_ACT_ALLOW" for n in r["names"]}
    for sc in ("bpf", "mount", "setns", "init_module", "open_by_handle_at", "keyctl", "kexec_load"):
        assert sc not in allowed, sc
    # unshare/clone chỉ được phép khi KHÔNG có CLONE_NEWUSER
    for r in prof["syscalls"]:
        if r["action"] == "SCMP_ACT_ALLOW" and {"unshare"} & set(r["names"]):
            assert r["args"][0]["value"] == 0x10000000
    clone3 = [r for r in prof["syscalls"] if r["names"] == ["clone3"]]
    assert clone3 and clone3[0]["action"] == "SCMP_ACT_ERRNO" and "excludes" not in clone3[0]


def test_read_only_rootfs_for_ids_and_traffic():
    rt = DockerRuntime.__new__(DockerRuntime)
    rt._seccomp_json = None
    rt.apparmor_profile = None
    ids = rt.build_create_kwargs(
        SID, Node(name="ids", kind=NodeKind.IDS, image="x"), Resources(), {}
    )
    assert ids["read_only"] is True
    assert "/var/log/suricata" in ids["tmpfs"]
    host = rt.build_create_kwargs(
        SID, Node(name="h1", kind=NodeKind.HOST, image="x"), Resources(), {}
    )
    assert host["read_only"] is False and host["tmpfs"] == {}


def test_exec_stream_reports_chunks_before_exit_and_bounds_output():
    from unittest.mock import MagicMock

    rt = DockerRuntime.__new__(DockerRuntime)
    rt.client = MagicMock()
    api = rt.client.api
    api.exec_create.return_value = {"Id": "fixture"}
    received = []

    def chunks():
        yield b"first\n"
        assert received == ["first\n"]
        yield b"\xc3"
        yield b"\xa9\nextra"

    api.exec_start.return_value = chunks()
    api.exec_inspect.return_value = {"ExitCode": 0}
    result = rt.exec_stream(
        MagicMock(id="container"),
        ["fixture"],
        timeout=5,
        on_output=received.append,
        max_output_chars=8,
    )
    assert result.exit_code == 0
    assert result.output == "first\né\n"
    assert "".join(received) == result.output
    api.exec_inspect.assert_called_once_with("fixture")
