"""WebSocket endpoints. Xác thực bằng `?ticket=` (POST /auth/ws-ticket).

/ws/sandboxes/{id}/events            : stream event của sandbox (node status, attack, check...)
/ws/sandboxes/{id}/nodes/{node}/terminal : web terminal (xterm.js)
/ws/scoreboard                       : leaderboard realtime
"""

from __future__ import annotations

import asyncio
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app.services import event_bus
from app.services.terminal_proxy import bridge_terminal

router = APIRouter(prefix="/ws")


async def _auth_ticket(ws: WebSocket, ticket: str | None) -> uuid.UUID | None:
    # TODO(ACCESS) [Step 6]: GETDEL ws:ticket:<ticket> trong Redis -> user_id; None nếu sai.
    #   Sau đó kiểm tra quyền với sandbox (owner hoặc staff).
    return None


async def _forward(ws: WebSocket, channel: str) -> None:
    async for msg in event_bus.subscribe(channel):
        await ws.send_text(msg)


@router.websocket("/sandboxes/{sandbox_id}/events")
async def sandbox_events(ws: WebSocket, sandbox_id: uuid.UUID, ticket: str | None = Query(None)):
    if await _auth_ticket(ws, ticket) is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    task = asyncio.create_task(_forward(ws, event_bus.sandbox_channel(str(sandbox_id))))
    try:
        while True:
            await ws.receive_text()  # giữ kết nối; client có thể gửi "ping"
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()


@router.websocket("/sandboxes/{sandbox_id}/nodes/{node}/terminal")
async def node_terminal(
    ws: WebSocket, sandbox_id: uuid.UUID, node: str, ticket: str | None = Query(None)
):
    if await _auth_ticket(ws, ticket) is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    # TODO(ACCESS): tra SandboxNode -> container_name, kiểm tra student_access, lấy console.shell
    await bridge_terminal(ws, container_name="", shell="/bin/sh", user=None)


@router.websocket("/scoreboard")
async def scoreboard_ws(ws: WebSocket, ticket: str | None = Query(None)):
    if await _auth_ticket(ws, ticket) is None:
        await ws.close(code=4401)
        return
    await ws.accept()
    task = asyncio.create_task(_forward(ws, event_bus.SCOREBOARD_CHANNEL))
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
