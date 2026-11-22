"""Unit test vào/ra netns container của LinuxBridgeDriver — không cần root, chạy được trên Windows.

`_enter_netns` thay cho `IPRoute(netns=...)` (pyroute2 0.9 fork process con -> có thể deadlock
trong worker đa luồng). Ở đây giả lập os.open/os.close/setns để kiểm tra thứ tự: vào netns
container -> mở IPRoute -> đóng IPRoute -> LUÔN trả về netns gốc, kể cả khi lỗi.
"""

from __future__ import annotations

import errno

import pytest

from orchestrator.exceptions import NetworkError
from orchestrator.network import linux_bridge
from orchestrator.network.linux_bridge import LinuxBridgeDriver

PID = 4242
TARGET_FD, ORIGIN_FD = 100, 200


class FakeNs:
    """Giả lập os.open/os.close/_setns_net, ghi lại mọi lời gọi theo thứ tự."""

    def __init__(self, monkeypatch, *, missing=False, setns_fail_on=None):
        self.calls: list[tuple] = []
        self.open_fds: set[int] = set()
        self.missing = missing
        self.setns_fail_on = setns_fail_on
        monkeypatch.setattr(linux_bridge.os, "open", self._open)
        monkeypatch.setattr(linux_bridge.os, "close", self._close)
        monkeypatch.setattr(linux_bridge, "_setns_net", self._setns)

    def _open(self, path, flags):
        if path == f"/proc/{PID}/ns/net":
            if self.missing:
                raise FileNotFoundError(errno.ENOENT, "No such file", path)
            fd = TARGET_FD
        elif path == "/proc/thread-self/ns/net":
            fd = ORIGIN_FD
        else:
            raise AssertionError(f"open lạ: {path}")
        self.open_fds.add(fd)
        self.calls.append(("open", fd))
        return fd

    def _close(self, fd):
        self.open_fds.discard(fd)
        self.calls.append(("close", fd))

    def _setns(self, fd):
        self.calls.append(("setns", fd))
        if fd == self.setns_fail_on:
            raise OSError(errno.EPERM, "Operation not permitted")


def test_enter_netns_switches_and_restores(monkeypatch):
    ns = FakeNs(monkeypatch)
    with linux_bridge._enter_netns(PID):
        ns.calls.append(("body",))
    assert ns.calls == [
        ("open", TARGET_FD),
        ("open", ORIGIN_FD),
        ("setns", TARGET_FD),
        ("body",),
        ("setns", ORIGIN_FD),
        ("close", ORIGIN_FD),
        ("close", TARGET_FD),
    ]
    assert not ns.open_fds


def test_enter_netns_restores_when_body_raises(monkeypatch):
    ns = FakeNs(monkeypatch)
    with pytest.raises(ValueError, match="boom"), linux_bridge._enter_netns(PID):
        raise ValueError("boom")
    setns = [c for c in ns.calls if c[0] == "setns"]
    assert setns == [("setns", TARGET_FD), ("setns", ORIGIN_FD)]
    assert not ns.open_fds


def test_enter_netns_missing_pid_is_network_error(monkeypatch):
    ns = FakeNs(monkeypatch, missing=True)
    with pytest.raises(NetworkError, match=str(PID)), linux_bridge._enter_netns(PID):
        pytest.fail("không được chạy body khi PID đã chết")
    assert not [c for c in ns.calls if c[0] == "setns"]


def test_enter_netns_failed_setns_does_not_restore(monkeypatch):
    """setns vào container lỗi -> thread vẫn ở netns gốc, không gọi setns lần 2, đóng hết fd."""
    ns = FakeNs(monkeypatch, setns_fail_on=TARGET_FD)
    with pytest.raises(PermissionError), linux_bridge._enter_netns(PID):
        pytest.fail("không được chạy body khi setns lỗi")
    assert [c for c in ns.calls if c[0] == "setns"] == [("setns", TARGET_FD)]
    assert not ns.open_fds


def test_enter_netns_failed_restore_raises(monkeypatch):
    """Không trả được về netns gốc là lỗi nghiêm trọng -> phải nổ, không nuốt."""
    ns = FakeNs(monkeypatch, setns_fail_on=ORIGIN_FD)
    with pytest.raises(NetworkError, match="netns gốc"), linux_bridge._enter_netns(PID):
        pass
    assert not ns.open_fds


class FakeIPRoute:
    instances: list[FakeIPRoute] = []
    sink: list[tuple] = []

    def __init__(self, *args, **kwargs):
        # Không được truyền netns=... (đó là đường fork của pyroute2).
        assert not args and not kwargs, (args, kwargs)
        self.log = FakeIPRoute.sink
        self.log.append(("ipr-open",))
        FakeIPRoute.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.log.append(("ipr-close",))


def test_ns_opens_plain_iproute_inside_netns(monkeypatch):
    ns = FakeNs(monkeypatch)
    FakeIPRoute.sink = ns.calls
    FakeIPRoute.instances = []
    drv = LinuxBridgeDriver.__new__(LinuxBridgeDriver)  # bỏ qua __init__ (import pyroute2)
    drv._ipr_cls = FakeIPRoute

    with drv._ns(PID) as ipr:
        assert ipr is FakeIPRoute.instances[0]
        ns.calls.append(("op",))

    assert ns.calls == [
        ("open", TARGET_FD),
        ("open", ORIGIN_FD),
        ("setns", TARGET_FD),
        ("ipr-open",),  # socket netlink tạo SAU setns -> thuộc netns container
        ("op",),
        ("ipr-close",),
        ("setns", ORIGIN_FD),  # rồi mới trả thread về netns gốc
        ("close", ORIGIN_FD),
        ("close", TARGET_FD),
    ]
