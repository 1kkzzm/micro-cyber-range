"""Pub/Sub thời gian thực qua Redis.

Worker (sync) publish -> API (async) subscribe -> đẩy xuống WebSocket client.
Channel:
    sandbox:<id>   : node.status, provision.step/done/failed, attack.*, check.result, challenge.solved, ids.alert
    scoreboard     : score.updated

Mỗi event là JSON: {"type": "...", "ts": "...", ...payload}. Spec yêu cầu
node status cập nhật lên graph < 1s -> không polling, luôn push.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from datetime import UTC, datetime

import redis
import redis.asyncio as aioredis

from app.core.config import settings


def sandbox_channel(sandbox_id: str) -> str:
    return f"sandbox:{sandbox_id}"


SCOREBOARD_CHANNEL = "scoreboard"


def _encode(event: dict) -> str:
    return json.dumps({"ts": datetime.now(UTC).isoformat(), **event}, default=str)


# ---- sync (Celery worker) ------------------------------------------------- #
_sync_client: redis.Redis | None = None


def get_sync_redis() -> redis.Redis:
    """Client Redis đồng bộ dùng lại giữa các task của Celery worker."""
    global _sync_client
    if _sync_client is None:
        _sync_client = redis.Redis.from_url(settings.redis_url)
    return _sync_client


def publish_sync(channel: str, event: dict) -> None:
    get_sync_redis().publish(channel, _encode(event))


# ---- async (FastAPI) ------------------------------------------------------ #
_async_client: aioredis.Redis | None = None


def get_async_redis() -> aioredis.Redis:
    global _async_client
    if _async_client is None:
        _async_client = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _async_client


async def publish(channel: str, event: dict) -> None:
    await get_async_redis().publish(channel, _encode(event))


async def subscribe(
    channel: str, *, on_ready: Callable[[], Awaitable[None]] | None = None
) -> AsyncIterator[str]:
    """Trả message và báo sẵn sàng sau mỗi ACK subscribe từ Redis."""
    pubsub = get_async_redis().pubsub()
    try:
        await pubsub.subscribe(channel)
        async for msg in pubsub.listen():
            if msg.get("type") == "subscribe" and on_ready is not None:
                await on_ready()
            elif msg.get("type") == "message":
                yield msg["data"]
    finally:
        # Bỏ qua lỗi unsubscribe khi Redis đã mất kết nối để vẫn đóng được pubsub.
        with suppress(Exception):
            await pubsub.unsubscribe(channel)
        await pubsub.aclose()
