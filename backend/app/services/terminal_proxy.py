"""Cầu nối WebSocket (xterm.js) <-> docker exec TTY (Step 6).

    Browser xterm.js ──WS──► FastAPI ──HTTP upgrade (hijack)──► Docker Engine exec
                                       (qua docker-socket-proxy, chỉ cho phép EXEC)

Giao thức WS (giữa frontend và API), xem docs/07 §4.2:
    client -> server : frame binary = byte người dùng gõ/dán, đưa nguyên vào stdin
                       frame text   = lệnh điều khiển JSON {"type":"resize","cols":120,"rows":40}
    server -> client : frame binary = output TTY thô

Phân biệt bằng loại frame (binary/text) chứ không bằng nội dung, nên dán một chuỗi JSON giống
lệnh resize vào terminal vẫn đi thẳng vào shell.

Kết thúc phiên: Docker giữ đầu master của PTY, nên đóng socket không làm shell nhận hangup
(spike C5, docs/pr/spike-c5.md). Shell được bọc để in PID của nó ở dòng đầu; khi WS đóng, proxy
gửi `kill -HUP <pid>` như khi ngắt SSH: shell và chương trình foreground thoát, job đã cho chạy
nền vẫn sống.

Mục tiêu latency < 100ms: không buffer, chuyển ngay từng chunk.
"""

from __future__ import annotations

import asyncio
import json
import re
import shlex
import socket
from typing import Any, Protocol

import docker
import structlog
from docker.errors import APIError
from fastapi import WebSocket, WebSocketDisconnect

from app.services.ws_pump import pump
from orchestrator.topology.parser import parse_topology
from orchestrator.topology.schema import ConsoleType

log = structlog.get_logger()

PID_MARKER = b"__CRPID="
# `exec` thay process bằng shell thật nhưng giữ nguyên PID, nên PID in ra chính là PID của shell.
WRAPPER = 'echo "__CRPID=$$"; exec "$0" "$@"'
PID_TIMEOUT_SECONDS = 5.0
MAX_PID_BUF = 16384
MAX_TERMINAL_SIZE = 500
# docker exec không kế thừa TERM; thiếu nó thì vim/top không biết terminal hỗ trợ gì.
TERM = "xterm-256color"
CHUNK = 4096

WS_NORMAL = 1000
WS_INTERNAL_ERROR = 1011

POSIX_USER_RE = re.compile(r"^[a-zA-Z0-9_.-]+(:[a-zA-Z0-9_.-]+)?$")
MAX_SHELL_LEN = 256
MAX_USER_LEN = 64


class DockerExecAPI(Protocol):
    """Phần nhỏ của `docker.APIClient` mà proxy dùng (để test thay bằng bản giả)."""

    def exec_create(self, container: str, cmd: list[str], **kwargs: Any) -> dict: ...
    def exec_start(self, exec_id: str, **kwargs: Any) -> Any: ...
    def exec_resize(self, exec_id: str, height: int, width: int) -> None: ...
    def exec_inspect(self, exec_id: str) -> dict: ...
    def close(self) -> None: ...


def docker_api() -> docker.APIClient:
    """Client Docker riêng cho mỗi phiên terminal, đi qua `DOCKER_HOST` (docker-socket-proxy)."""
    return docker.from_env().api


def resolve_console(topology_yaml: str | None, node_name: str) -> tuple[str, str | None] | None:
    """Đọc `console.shell` và `console.user` của `node_name` từ topology YAML.

    Trả `None` nếu node không có trong topology hoặc `console.type != shell` (không có terminal).
    """
    if not topology_yaml:
        return ("/bin/sh", None)
    topo = parse_topology(topology_yaml)
    node = next((n for n in topo.nodes if n.name == node_name), None)
    if node is None or node.console.type != ConsoleType.SHELL:
        return None

    shell = node.console.shell
    if "shell" not in node.console.model_fields_set and node.image in (
        "cyberrange/host:latest",
        "cyberrange/server:latest",
    ):
        # BusyBox ash queries the cursor at startup and can consume early input.
        shell = "/bin/bash"
    if not shell or len(shell) > MAX_SHELL_LEN or any(ch in shell for ch in ("\x00", "\n", "\r")):
        raise ValueError("console.shell không hợp lệ")
    try:
        parts = shlex.split(shell)
    except ValueError as exc:
        raise ValueError("console.shell không hợp lệ") from exc
    if not parts:
        raise ValueError("console.shell không hợp lệ")

    user = node.console.user
    if user is not None and (len(user) > MAX_USER_LEN or not POSIX_USER_RE.fullmatch(user)):
        raise ValueError("console.user không hợp lệ")

    return (shell, user)


def parse_resize(text: str) -> tuple[int, int] | None:
    """Frame text -> (cols, rows) nếu là lệnh resize hợp lệ, ngược lại None (bỏ qua)."""
    try:
        msg = json.loads(text)
    except ValueError:
        return None
    if not isinstance(msg, dict) or msg.get("type") != "resize":
        return None
    cols, rows = msg.get("cols"), msg.get("rows")
    for v in (cols, rows):
        # bool là lớp con của int trong Python: {"cols": true} không được coi là 1.
        if type(v) is not int or not 1 <= v <= MAX_TERMINAL_SIZE:
            return None
    return cols, rows


def _start_exec(
    api: DockerExecAPI, container: str, shell: str, user: str | None
) -> tuple[str, Any, socket.socket]:
    cmd = ["/bin/sh", "-c", WRAPPER, *shlex.split(shell)]
    exec_id = api.exec_create(
        container, cmd, stdin=True, tty=True, user=user or "", environment={"TERM": TERM}
    )["Id"]
    stream = api.exec_start(exec_id, tty=True, socket=True)
    raw: socket.socket = getattr(stream, "_sock", stream)  # TCP trả về SocketIO bọc socket thô
    raw.setblocking(False)
    return exec_id, stream, raw


async def _read_pid(loop: asyncio.AbstractEventLoop, raw: socket.socket) -> tuple[str, bytes]:
    """Đọc dòng `__CRPID=<pid>` đầu tiên; trả về PID và phần output còn lại sau dòng đó."""
    buf = b""
    async with asyncio.timeout(PID_TIMEOUT_SECONDS):
        while True:
            chunk = await loop.sock_recv(raw, CHUNK)
            if not chunk:
                raise ConnectionError("shell thoát trước khi in PID")
            buf += chunk
            if len(buf) > MAX_PID_BUF:
                raise ValueError("output khởi tạo vượt quá giới hạn trước khi thấy PID")
            start = buf.find(PID_MARKER)
            end = buf.find(b"\n", start) if start != -1 else -1
            if end != -1:
                pid = buf[start + len(PID_MARKER) : end].strip()
                # Chặn PID <= 1 để không bao giờ gửi SIGHUP tới tiến trình init (PID 1).
                if not pid.isdigit() or int(pid) <= 1:
                    raise ValueError(f"dòng PID không hợp lệ: {pid!r}")
                return pid.decode(), buf[:start] + buf[end + 1 :]


async def _docker_to_ws(loop: asyncio.AbstractEventLoop, raw: socket.socket, ws: WebSocket) -> None:
    while True:
        data = await loop.sock_recv(raw, CHUNK)
        if not data:  # shell đã thoát (gõ `exit`, hoặc container dừng)
            return
        try:
            await ws.send_bytes(data)
        except WebSocketDisconnect:
            return


async def _ws_to_docker(
    loop: asyncio.AbstractEventLoop,
    raw: socket.socket,
    ws: WebSocket,
    api: DockerExecAPI,
    exec_id: str,
) -> None:
    while True:
        try:
            msg = await ws.receive()
        except WebSocketDisconnect:
            return
        if msg["type"] == "websocket.disconnect":
            return
        if msg.get("bytes") is not None:
            await loop.sock_sendall(raw, msg["bytes"])
        elif msg.get("text") is not None:
            size = parse_resize(msg["text"])
            if size is None:
                continue
            cols, rows = size
            try:
                await asyncio.to_thread(api.exec_resize, exec_id, height=rows, width=cols)
            except APIError as exc:  # resize lỗi không đáng để cắt phiên
                log.warning("terminal_resize_failed", error=repr(exc))


def _hangup(
    api: DockerExecAPI, container: str, exec_id: str, pid: str, user: str | None = None
) -> None:
    """SIGHUP vào shell nếu exec còn chạy (shell tự thoát thì PID có thể đã được tái sử dụng).

    Tự bắt lỗi vì có thể chạy nền sau khi handler đã bị hủy, không còn ai nhận exception.
    """
    try:
        if not api.exec_inspect(exec_id).get("Running"):
            return
        # Dùng cùng user với shell để tránh lỗi quyền khi phiên chạy bằng user thường (C6).
        kill_id = api.exec_create(container, ["kill", "-HUP", pid], user=user or "")["Id"]
        api.exec_start(kill_id)
    except Exception as exc:
        log.warning("terminal_hangup_failed", container=container, error=repr(exc))


async def _close(ws: WebSocket, code: int, reason: str = "") -> None:
    try:
        await ws.close(code=code, reason=reason)
    except (RuntimeError, WebSocketDisconnect):  # client đã đóng trước
        pass


async def bridge_terminal(
    ws: WebSocket,
    *,
    docker_api: DockerExecAPI,
    container_name: str,
    shell: str,
    user: str | None,
    close_api: bool = False,
) -> None:
    """Nối WS đã accept với một shell TTY mới trong `container_name` tới khi một bên đóng."""
    loop = asyncio.get_running_loop()
    startup = asyncio.create_task(
        asyncio.to_thread(_start_exec, docker_api, container_name, shell, user)
    )
    cancelled_during_startup = False
    try:
        try:
            exec_id, stream, raw = await asyncio.shield(startup)
        except asyncio.CancelledError:
            # Docker SDK vẫn chạy trong thread. Nhận lại socket trước khi dọn shell.
            cancelled_during_startup = True
            exec_id, stream, raw = await startup
    except Exception as exc:  # container không tồn tại, proxy từ chối, Docker lỗi...
        log.warning("terminal_exec_failed", container=container_name, error=repr(exc))
        if close_api:
            docker_api.close()
        if cancelled_during_startup:
            raise asyncio.CancelledError from exc
        await _close(ws, WS_INTERNAL_ERROR, "không mở được shell")
        return

    pid: str | None = None
    code, reason = WS_NORMAL, "shell đã đóng"
    closed_by_callback = False
    try:
        pid, rest = await _read_pid(loop, raw)
        if cancelled_during_startup:
            raise asyncio.CancelledError
        if rest:
            await ws.send_bytes(rest)
        error = await pump(
            _docker_to_ws(loop, raw, ws), _ws_to_docker(loop, raw, ws, docker_api, exec_id)
        )
        if error is not None:
            log.warning("terminal_stream_failed", container=container_name, error=repr(error))
            code, reason = WS_INTERNAL_ERROR, "lỗi terminal"
    except (TimeoutError, ConnectionError, ValueError, OSError) as exc:
        log.warning("terminal_start_failed", container=container_name, error=repr(exc))
        code, reason = WS_INTERNAL_ERROR, "không mở được shell"
    finally:
        raw.close()
        # Đóng tường minh lớp bọc SocketIO (nếu có) thay vì chờ GC thu dọn.
        if stream is not raw and hasattr(stream, "close"):
            stream.close()
        if pid is not None:
            # shield: nếu handler bị hủy (server tắt), lệnh hangup vẫn chạy xong trong thread.
            hangup = asyncio.ensure_future(
                asyncio.to_thread(_hangup, docker_api, container_name, exec_id, pid, user)
            )
            try:
                await asyncio.shield(hangup)
            except asyncio.CancelledError:
                if close_api:
                    # Trì hoãn đóng client tới khi thread _hangup xong để tránh race với requests.Session.
                    hangup.add_done_callback(lambda _: docker_api.close())
                    closed_by_callback = True
                raise
        if close_api and not closed_by_callback:
            docker_api.close()
    if cancelled_during_startup:
        raise asyncio.CancelledError
    await _close(ws, code, reason)
