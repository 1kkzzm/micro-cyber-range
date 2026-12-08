"""Run the built-in line protocol exercise over a TCP connection."""

from __future__ import annotations

import asyncio
import re
import secrets

from fastapi import HTTPException
from redis.exceptions import RedisError

from app.core.config import settings
from app.schemas.learning import TcpInstance
from app.services import event_bus, flag_service

_TTL = 600
_CODE = re.compile(rb"[A-Za-z0-9_-]{32}")
_PREFIX = "ctf:tcp:"


async def open_instance(user_id, challenge_id) -> TcpInstance:
    if not settings.ctf_tcp_port:
        raise HTTPException(503, "TCP practice is disabled on this deployment")
    redis = event_bus.get_async_redis()
    code = secrets.token_urlsafe(24)
    try:
        async with asyncio.timeout(2):
            if not await redis.set(f"{_PREFIX}limit:{user_id}", "1", ex=3, nx=True):
                raise HTTPException(429, "Wait a few seconds before opening another instance")
            await redis.set(
                f"{_PREFIX}{code}", flag_service.standalone_flag(user_id, challenge_id), ex=_TTL
            )
    except (RedisError, TimeoutError) as exc:
        raise HTTPException(503, "Could not open the TCP instance") from exc
    return TcpInstance(
        host=settings.ctf_tcp_public_host,
        port=settings.ctf_tcp_public_port,
        code=code,
        expires_in=_TTL,
    )


async def handle_connection(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    async def send(line: bytes) -> None:
        writer.write(line + b"\n")
        await writer.drain()

    try:
        async with asyncio.timeout(45):
            await send(b"Enter your instance code:")
            code = (await reader.readline()).strip()
            if not _CODE.fullmatch(code):
                await send(b"Invalid instance code.")
                return
            key = f"{_PREFIX}{code.decode()}"
            redis = event_bus.get_async_redis()
            async with asyncio.timeout(2):
                active = await redis.exists(key)
            if not active:
                await send(b"Instance expired or already completed.")
                return
            token = secrets.token_hex(6).encode()
            await send(b"Send this token backwards: " + token)
            if (await reader.readline()).strip() != token[::-1]:
                await send(b"Incorrect. Reconnect and try again.")
                return
            async with asyncio.timeout(2):
                flag = await redis.getdel(key)
            await send(flag.encode() if flag else b"Instance expired or already completed.")
    except (OSError, RedisError, TimeoutError, ValueError):
        pass
    finally:
        writer.close()


async def start_listener() -> asyncio.Server:
    clients: set[asyncio.Task] = set()

    def connect(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if len(clients) >= 32:
            writer.close()
            return
        task = asyncio.create_task(handle_connection(reader, writer))
        clients.add(task)
        task.add_done_callback(clients.discard)

    return await asyncio.start_server(connect, "0.0.0.0", settings.ctf_tcp_port, limit=128)
