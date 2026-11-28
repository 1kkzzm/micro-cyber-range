"""C5: cầu nối WS <-> docker exec TTY, dùng socketpair làm "Docker" giả.

`FakeDocker` đóng vai Docker Engine: `exec_start` trả về một đầu của socketpair, đầu kia
(`shell`) do test điều khiển như một shell thật (in PID, nhận stdin, gửi output, thoát).
"""

from __future__ import annotations

import asyncio
import socket
import threading
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models import AuditLog, SandboxNode, UserRole
from app.services import terminal_proxy, ws_ticket
from app.services.terminal_proxy import WRAPPER, parse_resize
from tests.test_ws_auth import _close_code, _sandbox, _user


class FakeDocker:
    def __init__(self, *, fail_create: bool = False, running_after_close: bool = True):
        self.proxy_side, self.shell = socket.socketpair()
        self.shell.settimeout(3)
        self.calls: list[tuple] = []
        self.resizes: list[tuple[int, int]] = []
        self.fail_create = fail_create
        self.running = running_after_close
        self.closed = False

    def exec_create(self, container, cmd, **kwargs):
        if self.fail_create:
            raise RuntimeError("No such container")
        self.calls.append((container, cmd, kwargs))
        return {"Id": f"exec{len(self.calls)}"}

    def exec_start(self, exec_id, **kwargs):
        if exec_id == "exec1":
            return SimpleNamespace(_sock=self.proxy_side, close=self.proxy_side.close)
        return b""  # exec phụ (kill -HUP)

    def exec_resize(self, exec_id, height, width):
        self.resizes.append((width, height))

    def exec_inspect(self, exec_id):
        return {"Running": self.running}

    def close(self):
        self.closed = True

    # ---- phía "shell" ---- #
    def boot(self, pid: bytes = b"42") -> None:
        self.shell.sendall(b"__CRPID=" + pid + b"\r\nprompt$ ")

    def read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.shell.recv(4096)
            if not chunk:
                break
            buf += chunk
        return buf

    def kills(self) -> list[list[str]]:
        return [cmd for _, cmd, _ in self.calls if cmd[0] == "kill"]


@pytest.fixture
async def lab():
    """Sandbox của sv1 với node h1 (cho student) và ids (ẩn với student)."""
    owner = await _user("sv1")
    sb = await _sandbox(owner)
    async with AsyncSessionLocal() as db:
        db.add_all(
            [
                SandboxNode(sandbox_id=sb.id, name="h1", kind="host", container_name="cr-h1"),
                SandboxNode(
                    sandbox_id=sb.id,
                    name="ids",
                    kind="ids",
                    container_name="cr-ids",
                    student_access=False,
                ),
                SandboxNode(sandbox_id=sb.id, name="r1", kind="router", container_name=None),
            ]
        )
        await db.commit()
    return SimpleNamespace(owner=owner, sandbox=sb)


@pytest.fixture
def fake_docker(monkeypatch) -> FakeDocker:
    fake = FakeDocker()
    monkeypatch.setattr(terminal_proxy, "docker_api", lambda: fake)
    return fake


async def _url(lab, node: str = "h1", user=None) -> str:
    ticket = await ws_ticket.issue((user or lab.owner).id)
    return f"/ws/sandboxes/{lab.sandbox.id}/nodes/{node}/terminal?ticket={ticket}"


def _session(url: str, fake: FakeDocker, script) -> int | None:
    """Mở terminal, chạy `script(ws)`, trả về close code nếu server đóng trong lúc chạy."""
    fake.boot()
    with TestClient(app).websocket_connect(url) as ws:
        try:
            script(ws)
        except WebSocketDisconnect as exc:
            return exc.code
    return None


# ---- parse_resize ----------------------------------------------------------- #


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"type":"resize","cols":120,"rows":40}', (120, 40)),
        ('{"type":"resize","cols":1,"rows":500}', (1, 500)),
        ('{"type":"resize","cols":0,"rows":40}', None),
        ('{"type":"resize","cols":501,"rows":40}', None),
        ('{"type":"resize","cols":"80","rows":24}', None),
        ('{"type":"resize","cols":true,"rows":24}', None),
        ('{"type":"resize","cols":80}', None),
        ('{"type":"other","cols":80,"rows":24}', None),
        ("[1,2]", None),
        ("không phải json", None),
    ],
)
def test_parse_resize(text, expected):
    assert parse_resize(text) == expected


# ---- luồng dữ liệu ----------------------------------------------------------- #


async def test_wraps_shell_to_learn_its_pid(lab, fake_docker):
    url = await _url(lab)
    _session(url, fake_docker, lambda ws: ws.receive_bytes())
    container, cmd, kwargs = fake_docker.calls[0]
    assert container == "cr-h1"
    assert cmd == ["/bin/sh", "-c", WRAPPER, "/bin/sh"]
    assert kwargs["tty"] is True and kwargs["stdin"] is True
    assert kwargs["environment"] == {"TERM": "xterm-256color"}


async def test_bytes_pass_through_unchanged(lab, fake_docker):
    url = await _url(lab)
    seen: dict = {}
    paste = b'{"type":"resize","cols":10,"rows":5}'
    keys = b"\x1b[A\x03" + "xin chào ✓".encode() + paste

    def script(ws):
        seen["first"] = ws.receive_bytes()  # dòng PID không được gửi cho browser
        ws.send_bytes(keys)
        seen["stdin"] = fake_docker.read(len(keys))
        fake_docker.shell.sendall(output)
        seen["out"] = ws.receive_bytes()

    output = "✓ ".encode() + b"\x00\xff"  # UTF-8 lẫn byte không phải UTF-8
    _session(url, fake_docker, script)
    assert seen["first"] == b"prompt$ "
    assert seen["stdin"] == keys  # Unicode và chuỗi JSON dán vào đều tới shell nguyên vẹn
    assert seen["out"] == output
    assert fake_docker.resizes == []  # JSON gửi dạng binary không bị hiểu là resize


async def test_text_frames_resize_and_invalid_ones_are_ignored(lab, fake_docker):
    url = await _url(lab)

    def script(ws):
        ws.receive_bytes()
        ws.send_text('{"type":"resize","cols":120,"rows":40}')
        ws.send_text('{"type":"resize","cols":9999,"rows":40}')
        ws.send_text("rác")
        ws.send_bytes(b"x")  # phiên vẫn sống sau các frame không hợp lệ
        assert fake_docker.read(1) == b"x"

    _session(url, fake_docker, script)
    assert fake_docker.resizes == [(120, 40)]


async def test_shell_exit_closes_websocket_normally(lab, fake_docker):
    url = await _url(lab)

    def script(ws):
        ws.receive_bytes()
        fake_docker.running = False
        fake_docker.shell.close()  # shell thoát (gõ exit)
        ws.receive_bytes()

    code = _session(url, fake_docker, script)
    assert code == 1000
    assert fake_docker.kills() == []  # shell đã tự thoát: không gửi tín hiệu vào PID cũ


def _wait(predicate, timeout=3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


async def test_client_close_hangs_up_shell(lab, fake_docker):
    url = await _url(lab)

    def disconnect(ws):
        ws.receive_bytes()
        ws.close()
        # TestClient hủy ASGI task khi rời context. Chờ cleanup trước khi rời
        # để kiểm tra chính hành vi websocket.disconnect.
        assert _wait(lambda: fake_docker.closed)
        assert fake_docker.kills() == [["kill", "-HUP", "42"]]
        assert fake_docker.read(1) == b""  # socket tới Docker đã đóng

    _session(url, fake_docker, disconnect)


async def test_exec_failure_closes_1011(lab, monkeypatch):
    fake = FakeDocker(fail_create=True)
    monkeypatch.setattr(terminal_proxy, "docker_api", lambda: fake)
    assert _close_code(await _url(lab)) == 1011


async def test_missing_pid_line_closes_1011(lab, fake_docker, monkeypatch):
    monkeypatch.setattr(terminal_proxy, "PID_TIMEOUT_SECONDS", 0.2)
    url = await _url(lab)

    def run():
        threading.Timer(0.05, lambda: fake_docker.shell.sendall(b"sh: not found\r\n")).start()
        return _close_code(url)

    assert run() == 1011


# ---- tra node và quyền -------------------------------------------------------- #


async def test_unknown_or_unprovisioned_node_is_4404(lab, fake_docker):
    for node in ("khong-co", "r1"):  # r1 chưa có container
        assert _close_code(await _url(lab, node)) == 4404
    assert fake_docker.calls == []


async def test_hidden_node_is_4403_for_student_but_open_for_staff(lab, fake_docker):
    assert _close_code(await _url(lab, "ids")) == 4403
    assert fake_docker.calls == []
    teacher = await _user("gv", UserRole.INSTRUCTOR)
    url = await _url(lab, "ids", teacher)
    _session(url, fake_docker, lambda ws: ws.receive_bytes())
    assert fake_docker.calls[0][0] == "cr-ids"


async def test_terminal_open_is_audited(lab, fake_docker):
    url = await _url(lab)
    _session(url, fake_docker, lambda ws: ws.receive_bytes())
    async with AsyncSessionLocal() as db:
        row = await db.scalar(select(AuditLog).where(AuditLog.action == "terminal.open"))
    assert row.user_id == lab.owner.id
    assert row.detail == {"sandbox_id": str(lab.sandbox.id), "node": "h1"}


class _FakeWS:
    def __init__(self) -> None:
        self.sent: list[bytes] = []
        self.closed: list[tuple[int, str]] = []
        self.disconnect = asyncio.Event()

    async def send_bytes(self, data: bytes) -> None:
        self.sent.append(data)

    async def receive(self) -> dict:
        await self.disconnect.wait()
        return {"type": "websocket.disconnect"}

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed.append((code, reason))


class _BlockingInspectDocker(FakeDocker):
    def __init__(self) -> None:
        super().__init__()
        self.inspect_started = threading.Event()
        self.release_inspect = threading.Event()

    def exec_inspect(self, exec_id):
        self.inspect_started.set()
        self.release_inspect.wait(timeout=3)
        return super().exec_inspect(exec_id)


async def test_rejects_pid_1_and_oversized_boot_output(lab, monkeypatch):
    fake1 = FakeDocker()
    monkeypatch.setattr(terminal_proxy, "docker_api", lambda: fake1)
    fake1.boot(b"1")
    assert _close_code(await _url(lab)) == 1011
    assert fake1.kills() == []

    fake2 = FakeDocker()
    monkeypatch.setattr(terminal_proxy, "docker_api", lambda: fake2)
    fake2.shell.sendall(b"A" * 20000)
    assert _close_code(await _url(lab)) == 1011
    assert fake2.kills() == []


async def test_hangup_uses_shell_user():
    fake = FakeDocker()
    fake.boot(b"42")
    ws = _FakeWS()
    ws.disconnect.set()
    await terminal_proxy.bridge_terminal(
        ws, docker_api=fake, container_name="cr-h1", shell="/bin/sh", user="student"
    )
    kill_calls = [(cmd, kw) for _, cmd, kw in fake.calls if cmd[0] == "kill"]
    assert kill_calls == [(["kill", "-HUP", "42"], {"user": "student"})]


async def test_cancel_during_hangup_defers_api_close():
    fake = _BlockingInspectDocker()
    fake.boot(b"42")
    ws = _FakeWS()
    task = asyncio.create_task(
        terminal_proxy.bridge_terminal(
            ws,
            docker_api=fake,
            container_name="cr-h1",
            shell="/bin/sh",
            user=None,
            close_api=True,
        )
    )
    for _ in range(100):
        if ws.sent:
            break
        await asyncio.sleep(0.01)
    ws.disconnect.set()
    assert await asyncio.to_thread(fake.inspect_started.wait, 3)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    # Trước khi thread _hangup xong thì docker_api chưa được đóng.
    assert fake.closed is False
    fake.release_inspect.set()
    for _ in range(100):
        if fake.closed:
            break
        await asyncio.sleep(0.01)
    assert fake.closed is True


async def test_cancel_during_docker_start_releases_exec_and_socket():
    started = threading.Event()
    release = threading.Event()
    worker_done = threading.Event()

    class BlockingStartDocker(FakeDocker):
        def exec_start(self, exec_id, **kwargs):
            if exec_id == "exec1":
                started.set()
                try:
                    assert release.wait(3)
                    return super().exec_start(exec_id, **kwargs)
                finally:
                    worker_done.set()
            return super().exec_start(exec_id, **kwargs)

    fake = BlockingStartDocker()
    fake.boot()
    task = asyncio.create_task(
        terminal_proxy.bridge_terminal(
            _FakeWS(),
            docker_api=fake,
            container_name="cr-h1",
            shell="/bin/sh",
            user=None,
            close_api=True,
        )
    )
    try:
        assert await asyncio.to_thread(started.wait, 3)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert await asyncio.to_thread(worker_done.wait, 3)
        assert fake.kills() == [["kill", "-HUP", "42"]]
        assert fake.proxy_side.fileno() == -1
        assert fake.closed
    finally:
        release.set()
        fake.proxy_side.close()
        fake.shell.close()
