"""Chuyển VNC từ một peer guacd tới loopback của node desktop đã được cấp quyền."""

from __future__ import annotations

import asyncio
import socket
import struct
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from ipaddress import IPv4Address
from typing import Any

import structlog

from app.services.terminal_proxy import DockerExecAPI
from app.services.ws_pump import pump

log = structlog.get_logger()
_CHUNK = 65536
_DOCKER_HEADER = struct.Struct("!B3xI")


def _start(api: DockerExecAPI, container_name: str, target_port: int) -> tuple[Any, socket.socket]:
    # Đường dẫn cố định. Docker proxy kiểm danh sách container được phép.
    cmd = ["socat", "-t", "1", "STDIO", f"TCP:127.0.0.1:{target_port},connect-timeout=2"]
    exec_id = api.exec_create(
        container_name, cmd, stdin=True, stdout=True, stderr=True, tty=False, user="1000:1000"
    )["Id"]
    stream = api.exec_start(exec_id, socket=True, tty=False)
    raw = getattr(stream, "_sock", stream)
    try:
        raw.setblocking(False)
    except OSError:
        stream.close()
        raise
    return stream, raw


async def _stdin(reader: asyncio.StreamReader, raw: socket.socket) -> None:
    loop = asyncio.get_running_loop()
    while chunk := await reader.read(_CHUNK):
        await loop.sock_sendall(raw, chunk)


async def _stdout(raw: socket.socket, writer: asyncio.StreamWriter) -> None:
    loop = asyncio.get_running_loop()
    while True:
        header = bytearray()
        while len(header) < _DOCKER_HEADER.size:
            chunk = await loop.sock_recv(raw, _DOCKER_HEADER.size - len(header))
            if not chunk:
                if header:
                    raise EOFError("Docker exec header chưa đủ")
                return
            header.extend(chunk)

        channel, length = _DOCKER_HEADER.unpack(header)
        if channel not in (1, 2):
            raise ValueError("Kênh Docker exec không hợp lệ")
        while length:
            chunk = await loop.sock_recv(raw, min(length, _CHUNK))
            if not chunk:
                raise EOFError("Docker exec payload chưa đủ")
            if channel == 1:
                writer.write(chunk)
                await writer.drain()
            length -= len(chunk)


async def _relay(
    api: DockerExecAPI,
    container_name: str,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    target_port: int,
) -> None:
    opened = None
    try:
        startup = asyncio.create_task(asyncio.to_thread(_start, api, container_name, target_port))
        try:
            opened = await asyncio.shield(startup)
        except asyncio.CancelledError:
            # Thread SDK vẫn có thể mở socket sau khi phiên đã bị hủy.
            opened = await startup
            raise
        _, raw = opened
        error = await pump(_stdin(reader, raw), _stdout(raw, writer))
        if error is not None:
            raise error
    finally:
        if opened is not None:
            stream, raw = opened
            with suppress(OSError):
                raw.shutdown(socket.SHUT_RDWR)
            raw.close()
            if stream is not raw:
                stream.close()
        writer.close()
        try:
            async with asyncio.timeout(1):
                await writer.wait_closed()
        except (ConnectionError, TimeoutError):
            writer.transport.abort()


@asynccontextmanager
async def open_vnc_relay(
    api: DockerExecAPI,
    container_name: str,
    *,
    bind_address: str,
    guacd_peer: str,
    target_port: int = 5900,
) -> AsyncIterator[int]:
    """Cấp cổng tạm trên mạng nội bộ cho đúng peer của một phiên guacd.

    Caller giữ Docker client, kiểm quyền và trạng thái node, rồi dùng địa chỉ
    peer của kết nối guacd đã thiết lập. Hai địa chỉ phải là IPv4 cụ thể.
    """
    bind = IPv4Address(bind_address)
    allowed = IPv4Address(guacd_peer)
    if bind.is_unspecified or allowed.is_unspecified:
        raise ValueError("Cầu nối cần địa chỉ bind và peer cụ thể")

    task = None
    connection = None

    def connect(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        nonlocal task, connection
        peer = writer.get_extra_info("peername")
        if task is not None or peer is None or peer[0] != str(allowed):
            writer.transport.abort()
            return
        listener.close()
        connection = writer
        task = asyncio.create_task(_relay(api, container_name, reader, writer, target_port))

    listener = await asyncio.start_server(
        connect, str(bind), 0, family=socket.AF_INET, start_serving=False
    )
    try:
        port = listener.sockets[0].getsockname()[1]
        await listener.start_serving()
        yield port
    finally:
        listener.close()
        if task is not None:
            task.cancel()
            # Task có thể bị hủy trước lần chạy đầu tiên.
            if connection is not None:
                connection.transport.abort()
            (result,) = await asyncio.gather(task, return_exceptions=True)
            if isinstance(result, Exception):
                log.warning("desktop_vnc_relay_failed", error_type=type(result).__name__)
        await listener.wait_closed()
