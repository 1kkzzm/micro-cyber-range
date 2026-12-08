"""C3: vé WebSocket dùng một lần và phân quyền ở cả 3 route WS.

Route WS được gọi qua Starlette TestClient: app chạy trên event loop riêng trong thread của
TestClient. Test async gọi TestClient trực tiếp, không bọc `asyncio.to_thread`; publish vào Redis
giả từ chính loop của app; đóng phiên êm trước khi rời context (xem `_close_gracefully`).
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from unittest.mock import AsyncMock

import fakeredis
import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy.exc import OperationalError
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.api.ws import routes as ws_routes
from app.core.config import settings
from app.core.security import hash_password
from app.db.session import AsyncSessionLocal
from app.main import app
from app.models import Sandbox, Scenario, User, UserRole
from app.services import event_bus, ws_ticket
from app.services.sandbox_service import get_sandbox_for_user

PING = '{"type":"ping"}'


async def _user(username: str, role: UserRole = UserRole.STUDENT) -> User:
    async with AsyncSessionLocal() as db:
        u = User(
            username=username,
            email=f"{username}@test.local",
            password_hash=hash_password("x"),
            role=role,
        )
        db.add(u)
        await db.commit()
        return u


async def _sandbox(owner: User) -> Sandbox:
    async with AsyncSessionLocal() as db:
        sc = Scenario(slug=f"sc-{uuid.uuid4().hex[:8]}", title="t", topology_yaml="")
        db.add(sc)
        await db.flush()
        sb = Sandbox(scenario_id=sc.id, owner_id=owner.id)
        db.add(sb)
        await db.commit()
        return sb


async def _deactivate(user: User) -> None:
    async with AsyncSessionLocal() as db:
        u = await db.get(User, user.id)
        u.is_active = False
        await db.commit()


def _close_code(url: str) -> int:
    """Mở WS, chờ server đóng và trả về close code."""
    with TestClient(app).websocket_connect(url) as ws:
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_text()
    return exc.value.code


def _wait_released(server: fakeredis.FakeServer, *channels: str, timeout: float = 3.0) -> bool:
    """Chờ tới khi không còn ai subscribe `channels` (server đã dọn xong subscription)."""
    redis = fakeredis.FakeRedis(server=server)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if not any(dict(redis.pubsub_numsub(*channels)).values()):
            time.sleep(0.1)  # cho handler chạy nốt pubsub.aclose() và trả về
            return True
        time.sleep(0.02)
    return False


def _close_gracefully(ws, server: fakeredis.FakeServer, *channels: str) -> None:
    """Khi thoát context, TestClient hủy app ngay lập tức. Lệnh hủy rơi giữa lúc handler đang dọn
    pubsub thì CancelledError lọt ra và test fail ngẫu nhiên. Vì vậy đóng trước và chờ dọn xong.
    """
    ws.close()
    assert _wait_released(server, *channels), "server không dọn subscription sau khi client đóng"


def _receive(url: str, channel: str, server: fakeredis.FakeServer) -> str:
    """Mở WS rồi publish liên tục vào `channel` cho tới khi client nhận được một message.

    Publish lặp lại vì pub/sub không giữ message: lần publish đầu có thể tới trước lúc server
    kịp subscribe. Publish chạy trong event loop của app (portal của TestClient), không từ thread
    khác, để không đụng asyncio.Queue của subscriber từ sai thread.
    """
    stop = threading.Event()

    async def publish() -> None:
        redis = event_bus.get_async_redis()
        while not stop.is_set():
            await redis.publish(channel, PING)
            await asyncio.sleep(0.05)

    with TestClient(app) as tc, tc.websocket_connect(url) as ws:
        task = tc.portal.start_task_soon(publish)
        try:
            msg = ws.receive_text()
        finally:
            stop.set()
            task.result(timeout=5)
        _close_gracefully(ws, server, channel)
        return msg


def _events_url(sandbox_id: uuid.UUID, ticket: str | None) -> str:
    query = f"?ticket={ticket}" if ticket is not None else ""
    return f"/ws/sandboxes/{sandbox_id}/events{query}"


# ---- cấp và tiêu thụ vé ---------------------------------------------------- #


async def test_endpoint_issues_ticket_with_ttl(client: AsyncClient, student_headers, fake_redis):
    r = await client.post("/api/v1/auth/ws-ticket", headers=student_headers)
    assert r.status_code == 200
    body = r.json()
    assert body["expires_in"] == settings.ws_ticket_seconds
    me = (await client.get("/api/v1/auth/me", headers=student_headers)).json()
    redis = fakeredis.FakeRedis(server=fake_redis, decode_responses=True)
    key = ws_ticket.KEY_PREFIX + body["ticket"]
    assert redis.get(key) == me["id"]
    assert 0 < redis.ttl(key) <= settings.ws_ticket_seconds


async def test_endpoint_requires_login(client: AsyncClient):
    r = await client.post("/api/v1/auth/ws-ticket")
    assert r.status_code == 401


async def test_ticket_is_single_use():
    user = await _user("sv1")
    ticket = await ws_ticket.issue(user.id)
    assert await ws_ticket.consume(ticket) == user.id
    assert await ws_ticket.consume(ticket) is None


async def test_concurrent_consume_only_one_wins():
    user = await _user("sv1")
    ticket = await ws_ticket.issue(user.id)
    results = await asyncio.gather(*(ws_ticket.consume(ticket) for _ in range(5)))
    assert results.count(user.id) == 1
    assert results.count(None) == 4


async def test_expired_ticket_is_rejected(fake_redis):
    user = await _user("sv1")
    ticket = await ws_ticket.issue(user.id)
    fakeredis.FakeRedis(server=fake_redis).pexpire(ws_ticket.KEY_PREFIX + ticket, 1)
    await asyncio.sleep(0.01)
    assert await ws_ticket.consume(ticket) is None


@pytest.mark.parametrize("ticket", [None, "", "khong-ton-tai", "x" * 500])
async def test_invalid_ticket_values(ticket):
    assert await ws_ticket.consume(ticket) is None


# ---- quyền sandbox --------------------------------------------------------- #


async def test_get_sandbox_for_user_rules():
    owner = await _user("sv1")
    other = await _user("sv2")
    teacher = await _user("gv", UserRole.INSTRUCTOR)
    sb = await _sandbox(owner)
    async with AsyncSessionLocal() as db:
        assert (await get_sandbox_for_user(db, sb.id, owner)).id == sb.id
        assert (await get_sandbox_for_user(db, sb.id, teacher)).id == sb.id
        with pytest.raises(HTTPException) as e403:
            await get_sandbox_for_user(db, sb.id, other)
        with pytest.raises(HTTPException) as e404:
            await get_sandbox_for_user(db, uuid.uuid4(), teacher)
    assert e403.value.status_code == 403
    assert e404.value.status_code == 404


# ---- route WS --------------------------------------------------------------- #


async def test_events_owner_receives_and_ticket_cannot_be_reused(fake_redis):
    owner = await _user("sv1")
    sb = await _sandbox(owner)
    ticket = await ws_ticket.issue(owner.id)
    url = _events_url(sb.id, ticket)
    channel = event_bus.sandbox_channel(str(sb.id))
    assert _receive(url, channel, fake_redis) == PING
    assert _close_code(url) == 4401


@pytest.mark.parametrize("ticket", [None, "sai-ve"])
async def test_events_without_valid_ticket_is_4401(ticket):
    sb = await _sandbox(await _user("sv1"))
    assert _close_code(_events_url(sb.id, ticket)) == 4401


async def test_inactive_user_is_4401():
    owner = await _user("sv1")
    sb = await _sandbox(owner)
    ticket = await ws_ticket.issue(owner.id)
    await _deactivate(owner)
    assert _close_code(_events_url(sb.id, ticket)) == 4401


@pytest.mark.parametrize("change_role", [False, True])
async def test_active_websocket_rechecks_account_and_stops_its_stream(monkeypatch, change_role):
    owner = await _user("sv1")
    socket = AsyncMock()
    cleaned = asyncio.Event()
    monkeypatch.setattr(ws_routes, "WS_ACCOUNT_CHECK_SECONDS", 0.01)

    async def stream():
        try:
            async with AsyncSessionLocal() as db:
                account = await db.get(User, owner.id)
                if change_role:
                    account.role = UserRole.INSTRUCTOR
                else:
                    account.is_active = False
                await db.commit()
            await asyncio.Future()
        finally:
            cleaned.set()

    assert not await asyncio.wait_for(ws_routes._serve_for_account(socket, owner, stream()), 2)
    assert cleaned.is_set()
    socket.close.assert_awaited_once_with(code=4401)


async def test_database_unavailable_closes_websocket_with_1011(monkeypatch):
    user = await _user("sv1")
    ticket = await ws_ticket.issue(user.id)

    async def unavailable(self, *args, **kwargs):
        raise OperationalError("SELECT", {}, RuntimeError("database unavailable"))

    monkeypatch.setattr(AsyncSessionLocal.class_, "get", unavailable)
    assert _close_code(f"/ws/scoreboard?ticket={ticket}") == 1011


async def test_student_cannot_open_other_sandbox_is_4403():
    sb = await _sandbox(await _user("sv1"))
    other = await _user("sv2")
    url = _events_url(sb.id, await ws_ticket.issue(other.id))
    assert _close_code(url) == 4403


async def test_missing_sandbox_is_also_4403():
    teacher = await _user("gv", UserRole.INSTRUCTOR)
    url = _events_url(uuid.uuid4(), await ws_ticket.issue(teacher.id))
    assert _close_code(url) == 4403


@pytest.mark.parametrize("role", [UserRole.INSTRUCTOR, UserRole.ADMIN])
async def test_staff_can_open_any_sandbox(role, fake_redis):
    sb = await _sandbox(await _user("sv1"))
    staff = await _user("staff", role)
    url = _events_url(sb.id, await ws_ticket.issue(staff.id))
    channel = event_bus.sandbox_channel(str(sb.id))
    assert _receive(url, channel, fake_redis) == PING


async def test_scoreboard_requires_ticket(fake_redis):
    user = await _user("sv1")
    assert _close_code("/ws/scoreboard") == 4401
    url = f"/ws/scoreboard?ticket={await ws_ticket.issue(user.id)}"
    channel = event_bus.SCOREBOARD_CHANNEL
    assert _receive(url, channel, fake_redis) == PING


async def test_terminal_checks_sandbox_before_proxy():
    owner = await _user("sv1")
    other = await _user("sv2")
    sb = await _sandbox(owner)
    base = f"/ws/sandboxes/{sb.id}/nodes/h1/terminal?ticket="
    other_url = base + await ws_ticket.issue(other.id)
    assert _close_code(other_url) == 4403
    # Owner qua được phân quyền sandbox; sandbox chưa có node h1 nên đóng 4404.
    owner_url = base + await ws_ticket.issue(owner.id)
    assert _close_code(owner_url) == 4404
