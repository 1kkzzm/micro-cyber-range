"""Chọn cách mirror traffic sang IDS (A19, #92): tc mirred hoặc chế độ dự phòng hub.

Không cần root/netlink: thay `subprocess.run` (lệnh tc) và IPRoute bằng bản giả.
"""

import subprocess
from types import SimpleNamespace

import pytest

from orchestrator.exceptions import NetworkError
from orchestrator.network import linux_bridge
from orchestrator.network.linux_bridge import LinuxBridgeDriver, TcUnsupportedError

BRIDGE_IDX = 10
LINKS = {"cvaaaaaa000": 1, "cvaaaaaa010": 2, "cvaaaaaa020": 3, "cbaaaaaa00": BRIDGE_IDX}
MASTERS = {1: BRIDGE_IDX, 2: BRIDGE_IDX, 3: None}


class FakeIPRoute:
    """Ghi lại lệnh `link set`; interface 1, 2 là port của bridge 10, interface 3 không thuộc bridge."""

    calls: list = []
    masters: dict = MASTERS

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def link_lookup(self, ifname):
        return [LINKS[ifname]] if ifname in LINKS else []

    def get_links(self, idx):
        return [SimpleNamespace(get_attr=lambda name: self.masters.get(idx))]

    def link(self, cmd, **kwargs):
        self.calls.append((cmd, kwargs))


def make_driver(mode: str) -> LinuxBridgeDriver:
    drv = LinuxBridgeDriver.__new__(LinuxBridgeDriver)  # bỏ qua __init__ (import pyroute2)
    drv._ipr_cls = FakeIPRoute
    drv.ids_mirror = mode
    drv._tc_classifier = None
    FakeIPRoute.calls = []
    FakeIPRoute.masters = MASTERS
    return drv


def fake_tc(monkeypatch, *, fail_with: str | None = None, kinds=("matchall",)):
    """subprocess.run giả cho lệnh tc; `fail_with` = stderr khi thêm filter thuộc `kinds`."""
    ran: list[list[str]] = []

    def run(argv, **kwargs):
        ran.append(argv)
        if fail_with and "add" in argv and any(k in argv for k in kinds):
            return subprocess.CompletedProcess(argv, 2, "", fail_with)
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(linux_bridge.subprocess, "run", run)
    return ran


# --------------------------------------------------------------------------- #
# Chọn chế độ
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("arg", "env", "expected"),
    [(None, None, "auto"), (None, "HUB", "hub"), ("tc", "hub", "tc"), (None, " tc ", "tc")],
)
def test_mode_from_argument_or_env(monkeypatch, arg, env, expected):
    if env is None:
        monkeypatch.delenv("ORCH_IDS_MIRROR", raising=False)
    else:
        monkeypatch.setenv("ORCH_IDS_MIRROR", env)
    assert linux_bridge._ids_mirror_mode(arg) == expected


def test_invalid_mode_rejected():
    with pytest.raises(ValueError, match="ORCH_IDS_MIRROR"):
        linux_bridge._ids_mirror_mode("span")


# --------------------------------------------------------------------------- #
# tc mirred
# --------------------------------------------------------------------------- #
def test_tc_mode_mirrors_every_source(monkeypatch):
    ran = fake_tc(monkeypatch)
    make_driver("tc").mirror_to(source_ifnames=["cvaaaaaa000", "cvaaaaaa010"], target_ifname="x")
    adds = [argv for argv in ran if "add" in argv and "matchall" in argv]
    assert [argv[argv.index("dev") + 1] for argv in adds] == ["cvaaaaaa000", "cvaaaaaa010"]
    assert all(argv[-1] == "x" and "mirred" in argv for argv in adds)
    assert FakeIPRoute.calls == []  # không đụng tới bridge


def test_no_sources_does_nothing(monkeypatch):
    ran = fake_tc(monkeypatch)
    make_driver("auto").mirror_to(source_ifnames=[], target_ifname="x")
    assert ran == [] and FakeIPRoute.calls == []


@pytest.mark.parametrize(
    "stderr",
    [
        "Error: Specified action not found.",
        'Unknown filter "matchall", hence option "action" is unparsable',
        "Error: Specified qdisc kind is unknown.",
        "RTNETLINK answers: No such file or directory",
        "RTNETLINK answers: Operation not supported",
    ],
)
def test_unsupported_kernel_is_classified(monkeypatch, stderr):
    fake_tc(monkeypatch, fail_with=stderr, kinds=("matchall", "u32"))
    with pytest.raises(TcUnsupportedError):
        make_driver("tc").mirror_to(source_ifnames=["cvaaaaaa000"], target_ifname="x")


def test_other_tc_errors_are_plain_network_errors(monkeypatch):
    """Lỗi thao tác (vd interface biến mất) không được coi là "kernel thiếu module"."""
    fake_tc(monkeypatch, fail_with='Cannot find device "cvaaaaaa000"', kinds=("matchall", "u32"))
    drv = make_driver("auto")
    with pytest.raises(NetworkError) as exc:
        drv.mirror_to(source_ifnames=["cvaaaaaa000"], target_ifname="x")
    assert not isinstance(exc.value, TcUnsupportedError)
    assert drv.ids_mirror == "auto" and FakeIPRoute.calls == []


def test_missing_tc_binary_is_unsupported(monkeypatch):
    def run(argv, **kwargs):
        raise FileNotFoundError("tc")

    monkeypatch.setattr(linux_bridge.subprocess, "run", run)
    with pytest.raises(TcUnsupportedError, match="iproute2"):
        make_driver("tc").mirror_to(source_ifnames=["cvaaaaaa000"], target_ifname="x")


# --------------------------------------------------------------------------- #
# Chế độ hub
# --------------------------------------------------------------------------- #
def test_hub_mode_turns_bridge_into_hub_and_attaches_ids(monkeypatch):
    ran = fake_tc(monkeypatch)
    make_driver("hub").mirror_to(
        source_ifnames=["cvaaaaaa000", "cvaaaaaa010"], target_ifname="cvaaaaaa020"
    )
    assert ran == []  # không thử tc
    assert FakeIPRoute.calls == [
        ("set", {"index": BRIDGE_IDX, "kind": "bridge", "br_ageing_time": 0}),
        ("set", {"index": 3, "master": BRIDGE_IDX}),
    ]


def test_without_matchall_uses_u32_and_remembers(monkeypatch):
    """Kernel WSL2 5.15: không có cls_matchall nhưng có cls_u32 + act_mirred -> vẫn là tc, không hub."""
    ran = fake_tc(monkeypatch, fail_with="Error: Specified filter kind not found.")
    drv = make_driver("auto")
    drv.mirror_to(source_ifnames=["cvaaaaaa000", "cvaaaaaa010"], target_ifname="x")
    adds = [argv for argv in ran if "add" in argv and "filter" in argv]
    ok = [argv for argv in adds if "u32" in argv]
    assert [argv[argv.index("dev") + 1] for argv in ok] == ["cvaaaaaa000", "cvaaaaaa010"]
    assert all(argv[-6:] == ["action", "mirred", "egress", "mirror", "dev", "x"] for argv in ok)
    assert sum("matchall" in argv for argv in adds) == 1  # chỉ thử matchall 1 lần
    assert drv.ids_mirror == "auto" and drv._tc_classifier == "u32"
    assert FakeIPRoute.calls == []


def test_existing_filter_is_deleted_with_its_kind(monkeypatch):
    ran: list[list[str]] = []

    def run(argv, **kwargs):
        ran.append(argv)
        out = "filter protocol all pref 1 u32 chain 0" if "show" in argv else ""
        return subprocess.CompletedProcess(argv, 0, out, "")

    monkeypatch.setattr(linux_bridge.subprocess, "run", run)
    make_driver("tc").mirror_to(source_ifnames=["cvaaaaaa000"], target_ifname="x")
    deletes = [argv for argv in ran if "del" in argv]
    assert len(deletes) == 1 and deletes[0][-1] == "u32"


def test_auto_falls_back_to_hub_and_remembers(monkeypatch, caplog):
    ran = fake_tc(
        monkeypatch, fail_with="Error: Specified action not found.", kinds=("matchall", "u32")
    )
    drv = make_driver("auto")
    drv.mirror_to(source_ifnames=["cvaaaaaa000"], target_ifname="cvaaaaaa020")
    assert drv.ids_mirror == "hub"
    assert ("set", {"index": 3, "master": BRIDGE_IDX}) in FakeIPRoute.calls
    assert "chế độ hub" in caplog.text
    # Sandbox sau: đi thẳng chế độ hub, không thử tc nữa
    tried = len(ran)
    drv.mirror_to(source_ifnames=["cvaaaaaa010"], target_ifname="cvaaaaaa020")
    assert len(ran) == tried


def test_tc_mode_does_not_fall_back(monkeypatch):
    fake_tc(monkeypatch, fail_with="Error: Specified action not found.", kinds=("matchall", "u32"))
    drv = make_driver("tc")
    with pytest.raises(TcUnsupportedError):
        drv.mirror_to(source_ifnames=["cvaaaaaa000"], target_ifname="cvaaaaaa020")
    assert FakeIPRoute.calls == []


def test_hub_requires_a_bridge(monkeypatch):
    drv = make_driver("hub")
    FakeIPRoute.masters = {1: None, 2: None, 3: None}
    with pytest.raises(NetworkError, match="không thuộc bridge"):
        drv.mirror_to(source_ifnames=["cvaaaaaa000"], target_ifname="cvaaaaaa020")


def test_hub_with_several_bridges_monitors_the_first(monkeypatch, caplog):
    drv = make_driver("hub")
    FakeIPRoute.masters = {1: BRIDGE_IDX, 2: 11, 3: None}
    drv.mirror_to(source_ifnames=["cvaaaaaa000", "cvaaaaaa010"], target_ifname="cvaaaaaa020")
    assert ("set", {"index": 3, "master": BRIDGE_IDX}) in FakeIPRoute.calls
    assert "1 segment" in caplog.text
