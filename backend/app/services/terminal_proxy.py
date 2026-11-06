"""Cầu nối WebSocket (xterm.js) <-> docker exec TTY (Step 6).

    Browser xterm.js ──WS──► FastAPI ──HTTP upgrade (hijack)──► Docker Engine exec
                                       (qua docker-socket-proxy, chỉ cho phép EXEC)

Giao thức WS (giữa frontend và API):
    client -> server : text/binary = phím người dùng gõ (gửi thẳng vào stdin)
                       JSON {"type":"resize","cols":120,"rows":40} = đổi kích thước
    server -> client : binary = output TTY

Mục tiêu latency < 100ms: không buffer, gửi ngay từng chunk; TCP_NODELAY.
"""

from __future__ import annotations

from fastapi import WebSocket


async def bridge_terminal(
    ws: WebSocket, *, container_name: str, shell: str, user: str | None
) -> None:
    # TODO(ACCESS) [Step 6]:
    #   1. exec_id = docker_client.api.exec_create(container_name, [shell], tty=True,
    #                                             stdin=True, user=user or "")["Id"]
    #   2. sock = docker_client.api.exec_start(exec_id, tty=True, socket=True, demux=False)
    #      -> sock._sock là socket raw (blocking). Đặt setblocking(False).
    #   3. Chạy 2 coroutine song song (asyncio.TaskGroup):
    #        a) ws -> sock : nhận message; nếu JSON resize -> api.exec_resize(exec_id, h, w)
    #                        ngược lại -> loop.sock_sendall(sock, data)
    #        b) sock -> ws : data = await loop.sock_recv(sock, 4096); ws.send_bytes(data)
    #   4. Khi 1 bên đóng -> hủy bên kia, đóng sock.
    #   5. Ghi AuditLog "terminal.open" (user, sandbox, node) — không log nội dung phím.
    # Tham khảo: docker-py `api.exec_start(socket=True)`; Portainer/ttyd dùng cùng nguyên lý.
    await ws.close(code=1011, reason="terminal proxy chưa hiện thực")
