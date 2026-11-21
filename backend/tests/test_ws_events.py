"""C4: Redis pub/sub -> WebSocket, cách ly theo sandbox và dọn subscription khi ngắt."""

from __future__ import annotations

import asyncio
import threading
import time
import uuid

import fakeredis
from redis.exceptions import ConnectionError as RedisConnectionError
from starlette.testclient import TestClient

from app.main import app
from app.models import UserRole
from app.services import event_bus, ws_ticket
from app.services.ws_pump import pump
from tests.test_ws_auth import (
    _close_code,
    _close_gracefully,
    _events_url,
    _sandbox,
    _user,
    _wait_released,
)


def _wait_until(predicate, timeout: float = 3.0) -> bool:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _numsub(server: fakeredis.FakeServer, channel: str) -> int:
    return dict(fakeredis.FakeRedis(server=server).pubsub_numsub(channel)).get(channel.encode(), 0)


# ---- pump ------------------------------------------------------------------- #


async def test_pump_cancels_and_awaits_the_other_task():
    cleaned = asyncio.Event()

    async def forever():
        try:
            await asyncio.sleep(3600)
        finally:
            cleaned.set()

    async def quick():
        return "xong"

    assert await pump(forever(), quick()) is None
    assert cleaned.is_set()  # finally của task bị hủy đã chạy xong trước khi pump trả về


async def test_pump_returns_first_error():
    async def boom():
        raise RedisConnectionError("down")

    error = await pump(asyncio.sleep(3600), boom())
    assert isinstance(error, RedisConnectionError)


async def test_pump_cancelled_from_outside_cancels_children():
    cleaned = asyncio.Event()

    async def forever():
        try:
            await asyncio.sleep(3600)
        finally:
            cleaned.set()

    outer = asyncio.create_task(pump(forever(), asyncio.sleep(3600)))
    await asyncio.sleep(0.01)
    outer.cancel()
    await asyncio.gather(outer, return_exceptions=True)
    assert cleaned.is_set()


# ---- route WS ---------------------------------------------------------------- #


def _collect_alternating(
    url: str, mine: str, other: str, server: fakeredis.FakeServer, count: int = 3
) -> list[str]:
    """Publish xen kẽ vào kênh của mình và kênh sandbox khác, thu `count` message nhận được.

    Publish trong loop của app và đóng phiên êm, cùng lý do với `_receive` (test_ws_auth.py).
    """
    stop = threading.Event()

    async def publish() -> None:
        redis = event_bus.get_async_redis()
        i = 0
        while not stop.is_set():
            await redis.publish(other, f'{{"type":"node.status","from":"other","i":{i}}}')
            await redis.publish(mine, f'{{"type":"node.status","from":"mine","i":{i}}}')
            i += 1
            await asyncio.sleep(0.03)

    with TestClient(app) as tc, tc.websocket_connect(url) as ws:
        task = tc.portal.start_task_soon(publish)
        try:
            got = [ws.receive_text() for _ in range(count)]
        finally:
            stop.set()
            task.result(timeout=5)
        _close_gracefully(ws, server, mine)
        return got


async def test_events_are_isolated_per_sandbox(fake_redis):
    owner = await _user("sv1")
    mine = await _sandbox(owner)
    other = await _sandbox(await _user("sv2"))
    url = _events_url(mine.id, await ws_ticket.issue(owner.id))
    got = _collect_alternating(
        url,
        event_bus.sandbox_channel(str(mine.id)),
        event_bus.sandbox_channel(str(other.id)),
        fake_redis,
    )
    assert len(got) == 3
    assert all('"from":"mine"' in m for m in got)


def _connect_then_disconnect(url: str, server, channel: str) -> tuple[bool, bool]:
    with TestClient(app).websocket_connect(url) as ws:
        subscribed = _wait_until(lambda: _numsub(server, channel) == 1)
        ws.close()  # client ngắt; chờ ngay trong context (xem _close_gracefully)
        released = _wait_released(server, channel)
    return subscribed, released


async def test_disconnect_releases_subscription(fake_redis):
    owner = await _user("sv1")
    sb = await _sandbox(owner)
    channel = event_bus.sandbox_channel(str(sb.id))
    url = _events_url(sb.id, await ws_ticket.issue(owner.id))
    subscribed, released = _connect_then_disconnect(url, fake_redis, channel)
    assert subscribed, "server phải subscribe kênh của sandbox khi client kết nối"
    assert released, "client ngắt thì subscription phải được dọn (numsub về 0)"


async def test_scoreboard_disconnect_releases_subscription(fake_redis):
    user = await _user("gv", UserRole.INSTRUCTOR)
    url = f"/ws/scoreboard?ticket={await ws_ticket.issue(user.id)}"
    subscribed, released = _connect_then_disconnect(url, fake_redis, event_bus.SCOREBOARD_CHANNEL)
    assert subscribed and released


async def test_redis_failure_closes_socket_1011(monkeypatch):
    owner = await _user("sv1")
    sb = await _sandbox(owner)
    url = _events_url(sb.id, await ws_ticket.issue(owner.id))

    async def broken_subscribe(channel: str):
        raise RedisConnectionError("redis down")
        yield  # pragma: no cover — biến hàm thành async generator

    monkeypatch.setattr(event_bus, "subscribe", broken_subscribe)
    assert _close_code(url) == 1011


async def test_unknown_sandbox_never_subscribes(fake_redis):
    teacher = await _user("gv", UserRole.INSTRUCTOR)
    missing = uuid.uuid4()
    url = _events_url(missing, await ws_ticket.issue(teacher.id))
    assert _close_code(url) == 4403
    assert _numsub(fake_redis, event_bus.sandbox_channel(str(missing))) == 0
