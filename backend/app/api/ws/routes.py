"""WebSocket endpoints. Xác thực bằng `?ticket=` (POST /auth/ws-ticket), mỗi vé dùng một lần.

/ws/sandboxes/{id}/events            : stream event của sandbox (node status, attack, check...)
/ws/sandboxes/{id}/nodes/{node}/terminal : web terminal (xterm.js)
/ws/sandboxes/{id}/nodes/{node}/desktop  : managed VNC over Guacamole
/ws/scoreboard                       : leaderboard realtime

Khi từ chối, luôn `accept()` trước rồi mới `close(4401|4403)`. Nếu đóng trước khi accept,
Starlette trả HTTP 403 cho handshake, browser chỉ thấy mã 1006 và không phân biệt được vé hết
hạn (lấy vé mới rồi thử lại) với thiếu quyền (dừng hẳn).
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Coroutine
from contextlib import aclosing, suppress
from typing import Any

import structlog
from docker.errors import DockerException
from fastapi import (
    APIRouter,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
    WebSocketException,
)
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.db.session import AsyncSessionLocal
from app.models import Sandbox, SandboxNode, SandboxStatus, Scenario, User, UserRole
from app.services import (
    audit,
    desktop_access,
    desktop_session,
    event_bus,
    lab_operations,
    terminal_proxy,
    ws_ticket,
)
from app.services.sandbox_service import get_sandbox_for_user
from app.services.ws_pump import pump
from orchestrator.exceptions import TopologyValidationError
from orchestrator.naming import container_name
from orchestrator.state import SandboxState
from orchestrator.topology import parse_topology
from orchestrator.topology.schema import DESKTOP_PORTS, NodeKind

router = APIRouter(prefix="/ws")
log = structlog.get_logger()

WS_UNAUTHORIZED = 4401  # vé sai, hết hạn, đã dùng; hoặc tài khoản bị khóa
WS_FORBIDDEN = 4403  # đăng nhập hợp lệ nhưng không có quyền với sandbox/node
WS_NOT_FOUND = 4404  # node không tồn tại, chưa có container, hoặc console.type != shell
WS_NOT_RUNNING = 4409  # node chưa ở trạng thái running (pending/stopped/error)
WS_INTERNAL_ERROR = 1011
WS_ACCOUNT_CHECK_SECONDS = 5


async def _authenticate(ticket: str | None) -> User | None:
    """Vé -> User còn hoạt động. None nếu vé không dùng được hoặc tài khoản bị khóa."""
    user_id = await ws_ticket.consume(ticket)
    if user_id is None:
        return None
    # Session ngắn: WebSocket có thể sống hàng giờ, không được giữ kết nối DB suốt phiên.
    async with AsyncSessionLocal() as db:
        user = await db.get(User, user_id)
    return user if user is not None and user.is_active else None


async def _can_open_sandbox(user: User, sandbox_id: uuid.UUID) -> bool:
    """Owner hoặc staff. Sandbox không tồn tại cũng trả False để không lộ ID nào có thật."""
    async with AsyncSessionLocal() as db:
        try:
            await get_sandbox_for_user(db, sandbox_id, user)
        except HTTPException:
            return False
    return True


async def _reject(ws: WebSocket, code: int, subprotocol: str | None = None) -> None:
    await ws.accept(subprotocol=subprotocol)
    await ws.close(code=code)


async def _open(
    ws: WebSocket,
    ticket: str | None,
    sandbox_id: uuid.UUID | None = None,
    *,
    subprotocol: str | None = None,
) -> User | None:
    """Xác thực và phân quyền rồi accept. Thất bại thì socket đã được đóng và trả None.

    Mọi kiểm tra chạy xong trước khi subscribe Redis hay gọi Docker.
    """
    try:
        user = await _authenticate(ticket)
        if user is None:
            await _reject(ws, WS_UNAUTHORIZED, subprotocol)
            return None
        if sandbox_id is not None and not await _can_open_sandbox(user, sandbox_id):
            await _reject(ws, WS_FORBIDDEN, subprotocol)
            return None
    except (RedisError, SQLAlchemyError):
        await _reject(ws, WS_INTERNAL_ERROR, subprotocol)
        return None
    await ws.accept(subprotocol=subprotocol)
    return user


async def _watch_account(user: User) -> None:
    while True:
        await asyncio.sleep(WS_ACCOUNT_CHECK_SECONDS)
        try:
            async with asyncio.timeout(3), AsyncSessionLocal() as db:
                account = (
                    await db.execute(
                        select(User.role, User.is_active, User.token_version).where(
                            User.id == user.id
                        )
                    )
                ).one_or_none()
        except (SQLAlchemyError, TimeoutError) as exc:
            raise WebSocketException(code=WS_INTERNAL_ERROR) from exc
        if (
            account is None
            or not account.is_active
            or account.role != user.role
            or account.token_version != user.token_version
        ):
            raise WebSocketException(code=WS_UNAUTHORIZED)


async def _serve_for_account(ws: WebSocket, user: User, *coros: Coroutine[Any, Any, None]) -> bool:
    error = await pump(*coros, _watch_account(user))
    if isinstance(error, WebSocketException):
        with suppress(RuntimeError, WebSocketDisconnect):
            await ws.close(code=error.code)
        return False
    if error is not None:
        raise error
    return True


async def _forward(
    ws: WebSocket, channel: str, *, staff_only_filter: bool = False, stream_ready: bool = False
) -> None:
    """Redis -> client. Kết thúc khi Redis lỗi hoặc gửi cho client thất bại."""

    async def send_ready() -> None:
        await ws.send_json({"type": "stream.ready"})

    try:
        # Dùng aclosing để đóng pubsub ngay nếu client ngắt đúng lúc đang gửi frame.
        async with aclosing(
            event_bus.subscribe(channel, on_ready=send_ready if stream_ready else None)
        ) as messages:
            async for msg in messages:
                if staff_only_filter:
                    try:
                        kind = json.loads(msg).get("type", "")
                    except (ValueError, AttributeError):
                        continue
                    if not isinstance(kind, str) or kind.startswith(("attack.", "campaign.")):
                        continue
                await ws.send_text(msg)
    except WebSocketDisconnect:
        return


async def _drain(ws: WebSocket) -> None:
    """Client -> server. Bỏ qua mọi message (client có thể gửi "ping"); trả về khi client ngắt."""
    try:
        while True:
            msg = await ws.receive()
            # Dùng receive() thay receive_text() để frame binary không gây KeyError('text').
            if msg.get("type") == "websocket.disconnect":
                return
    except WebSocketDisconnect:
        return


async def _stream(
    ws: WebSocket,
    user: User,
    channel: str,
    *,
    staff_only_filter: bool = False,
    stream_ready: bool = False,
) -> None:
    """Đẩy event của `channel` xuống client tới khi một trong hai chiều kết thúc.

    Client ngắt: `_drain` trả về, `pump` hủy `_forward` và chờ nó unsubscribe xong.
    Redis lỗi: `_forward` ném exception, đóng socket với 1011 để client biết mà kết nối lại.
    """
    try:
        await _serve_for_account(
            ws,
            user,
            _forward(ws, channel, staff_only_filter=staff_only_filter, stream_ready=stream_ready),
            _drain(ws),
        )
    except Exception as error:
        log.warning("ws_stream_failed", channel=channel, error=repr(error))
        try:
            await ws.close(code=WS_INTERNAL_ERROR)
        except (RuntimeError, WebSocketDisconnect):  # socket đã đóng từ phía client
            pass


@router.websocket("/sandboxes/{sandbox_id}/events")
async def sandbox_events(
    ws: WebSocket,
    sandbox_id: uuid.UUID,
    ticket: str | None = Query(None),
    stream_ready: bool = Query(False),
):
    user = await _open(ws, ticket, sandbox_id)
    if user is None:
        return
    await _stream(
        ws,
        user,
        event_bus.sandbox_channel(str(sandbox_id)),
        staff_only_filter=user.role == UserRole.STUDENT,
        stream_ready=stream_ready,
    )


@router.websocket("/sandboxes/{sandbox_id}/nodes/{node}/terminal")
async def node_terminal(
    ws: WebSocket, sandbox_id: uuid.UUID, node: str, ticket: str | None = Query(None)
):
    user = await _open(ws, ticket, sandbox_id)
    if user is None:
        return
    async with AsyncSessionLocal() as db:
        row = (
            await db.execute(
                select(SandboxNode, Sandbox, Scenario.topology_yaml)
                .join(Sandbox, SandboxNode.sandbox_id == Sandbox.id)
                .join(Scenario, Sandbox.scenario_id == Scenario.id)
                .where(SandboxNode.sandbox_id == sandbox_id, SandboxNode.name == node)
            )
        ).first()
        if row is None:
            await ws.close(code=WS_NOT_FOUND)
            return
        target, sandbox, topology_yaml = row
        if user.role == UserRole.STUDENT and not target.student_access:
            await ws.close(code=WS_FORBIDDEN)
            return
        pending = await db.scalar(lab_operations.pending_for(sandbox_id))
        if (
            sandbox.status != SandboxStatus.RUNNING
            or lab_operations.is_expired(sandbox.expires_at)
            or (pending is not None and pending.node in (None, node))
        ):
            await ws.close(code=WS_NOT_RUNNING)
            return
        try:
            console = terminal_proxy.resolve_console(topology_yaml, node)
        except (TopologyValidationError, ValueError) as exc:
            log.warning(
                "terminal_console_invalid",
                sandbox_id=str(sandbox_id),
                node=node,
                error=repr(exc),
            )
            await ws.close(code=WS_INTERNAL_ERROR)
            return
        if console is None:
            await ws.close(code=WS_NOT_FOUND)
            return
        if target.status != "running":
            await ws.close(code=WS_NOT_RUNNING)
            return
        if not target.container_name:
            await ws.close(code=WS_NOT_FOUND)
            return
        shell, console_user = console
        container = target.container_name
        audit.record(
            db,
            action="terminal.open",
            user_id=user.id,
            target_type="sandbox_node",
            target_id=str(target.id),
            detail={"sandbox_id": str(sandbox_id), "node": node},
        )
        await db.commit()
    try:
        api = await asyncio.to_thread(terminal_proxy.docker_api)
    except Exception as exc:  # docker-proxy không trả lời
        log.warning("terminal_docker_unavailable", error=repr(exc))
        await ws.close(code=WS_INTERNAL_ERROR)
        return
    await _serve_for_account(
        ws,
        user,
        terminal_proxy.bridge_terminal(
            ws,
            docker_api=api,
            container_name=container,
            shell=shell,
            user=console_user,
            close_api=True,
        ),
    )


@router.websocket("/sandboxes/{sandbox_id}/nodes/{node}/desktop")
async def node_desktop(
    ws: WebSocket, sandbox_id: uuid.UUID, node: str, ticket: str | None = Query(None)
):
    if "guacamole" not in ws.scope["subprotocols"]:
        await _reject(ws, WS_NOT_FOUND)
        return
    user = await _open(ws, ticket, sandbox_id, subprotocol="guacamole")
    if user is None:
        return
    if not settings.desktop_enabled:
        await ws.close(code=WS_NOT_FOUND)
        return

    async with AsyncSessionLocal() as db:
        row = (
            await db.execute(
                select(SandboxNode, Sandbox, Scenario.topology_yaml)
                .join(Sandbox, SandboxNode.sandbox_id == Sandbox.id)
                .join(Scenario, Sandbox.scenario_id == Scenario.id)
                .where(SandboxNode.sandbox_id == sandbox_id, SandboxNode.name == node)
            )
        ).first()
        if row is None:
            await ws.close(code=WS_NOT_FOUND)
            return
        target, sandbox, topology_yaml = row
        if user.role == UserRole.STUDENT and not target.student_access:
            await ws.close(code=WS_FORBIDDEN)
            return
        if target.kind != NodeKind.DESKTOP:
            await ws.close(code=WS_NOT_FOUND)
            return
        pending = await db.scalar(lab_operations.pending_for(sandbox_id))
        if (
            sandbox.status != SandboxStatus.RUNNING
            or target.status != "running"
            or lab_operations.is_expired(sandbox.expires_at)
            or (pending is not None and pending.node in (None, node))
        ):
            await ws.close(code=WS_NOT_RUNNING)
            return
        try:
            spec = parse_topology(topology_yaml).node(node)
            runtime = SandboxState.from_dict(sandbox.runtime_state).nodes[node]
        except (TopologyValidationError, KeyError, TypeError, ValueError):
            await ws.close(code=WS_NOT_FOUND)
            return
        container = container_name(str(sandbox_id), node)
        if (
            spec.kind != NodeKind.DESKTOP
            or spec.console.type not in DESKTOP_PORTS
            or runtime.status != "running"
            or target.container_name != container
            or runtime.container_name != container
        ):
            await ws.close(code=WS_NOT_FOUND)
            return
        protocol = spec.console.type
        password = desktop_access.desktop_password(
            str(sandbox_id), node, runtime.container_id, protocol
        )
        audit.record(
            db,
            action="desktop.open",
            user_id=user.id,
            target_type="sandbox_node",
            target_id=str(target.id),
            detail={"sandbox_id": str(sandbox_id), "node": node},
        )
        await db.commit()

    code = 1000
    try:
        api = await asyncio.to_thread(terminal_proxy.docker_api)
        try:
            if not await _serve_for_account(
                ws,
                user,
                desktop_session.serve_desktop(
                    ws,
                    api,
                    container,
                    guacd_host=settings.guacd_host,
                    password=password,
                    protocol=protocol,
                ),
            ):
                return
        finally:
            await asyncio.to_thread(api.close)
    except WebSocketDisconnect:
        return
    except (DockerException, OSError, desktop_session.DesktopProtocolError) as exc:
        log.warning(
            "desktop_session_failed",
            sandbox_id=str(sandbox_id),
            node=node,
            error_type=type(exc).__name__,
        )
        code = WS_INTERNAL_ERROR
    with suppress(RuntimeError, WebSocketDisconnect):
        await ws.close(code=code)


@router.websocket("/scoreboard")
async def scoreboard_ws(
    ws: WebSocket, ticket: str | None = Query(None), stream_ready: bool = Query(False)
):
    user = await _open(ws, ticket)
    if user is None:
        return
    await _stream(ws, user, event_bus.SCOREBOARD_CHANNEL, stream_ready=stream_ready)
