"""Phiên Guacamole cho WebSocket đã xác thực và cấp quyền."""

from __future__ import annotations

import asyncio
import codecs
import re
import socket
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect

from app.services.desktop_relay import open_vnc_relay
from app.services.terminal_proxy import DockerExecAPI
from app.services.ws_pump import pump
from orchestrator.topology.schema import DESKTOP_PORTS, ConsoleType

_SETUP_TIMEOUT = 10
_INPUT_LIMIT = 8192
_OUTPUT_LIMIT = 1024 * 1024
# Guacamole dùng ack xác nhận dữ liệu ảnh gửi qua stream.
_INPUT_ARITY = {"sync": 1, "key": 2, "mouse": 3, "size": 2, "nop": 0, "ack": 3}


class DesktopProtocolError(ValueError):
    """Phiên gửi dữ liệu sai định dạng hoặc guacd từ chối kết nối."""


def _encode(*fields: str) -> str:
    return ",".join(f"{len(field)}.{field}" for field in fields) + ";"


async def _read_instruction(
    reader: asyncio.StreamReader, *, limit: int = _OUTPUT_LIMIT
) -> list[str]:
    fields = []
    remaining = limit
    for _ in range(128):
        prefix = (await reader.readuntil(b"."))[:-1]
        if not prefix.isdigit() or len(prefix) > 7:
            raise DesktopProtocolError("Độ dài phần tử Guacamole không hợp lệ")
        length = int(prefix)
        if length > remaining:
            raise DesktopProtocolError("Thông điệp Guacamole vượt giới hạn")
        remaining -= length
        # Tiền tố đếm codepoint. EOF hoặc UTF-8 sai phải kết thúc phiên.
        decoder = codecs.getincrementaldecoder("utf-8")()
        parts = []
        while length:
            chunk = await reader.readexactly(min(length, 16384))
            text = decoder.decode(chunk)
            parts.append(text)
            length -= len(text)
        decoder.decode(b"", final=True)
        fields.append("".join(parts))
        separator = await reader.readexactly(1)
        if separator == b";":
            return fields
        if separator != b",":
            break
    raise DesktopProtocolError("Cấu trúc thông điệp Guacamole không hợp lệ")


async def _browser_instruction(text: str) -> list[str]:
    wire = text.encode("utf-8")
    if not wire or len(wire) > _INPUT_LIMIT:
        raise DesktopProtocolError("Thông điệp trình duyệt vượt giới hạn")
    reader = asyncio.StreamReader(limit=_INPUT_LIMIT)
    reader.feed_data(wire)
    reader.feed_eof()
    try:
        fields = await _read_instruction(reader, limit=_INPUT_LIMIT)
    except asyncio.IncompleteReadError:
        raise DesktopProtocolError("Thông điệp trình duyệt bị thiếu") from None
    if not reader.at_eof():
        raise DesktopProtocolError("Cần đúng một instruction mỗi WebSocket message")
    return fields


async def _negotiate(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    relay_host: str,
    relay_port: int,
    password: str,
    protocol: ConsoleType = ConsoleType.VNC,
    identity: str = "",
) -> None:
    writer.write(_encode("select", protocol.value).encode())
    await writer.drain()
    args = await _read_instruction(reader, limit=_INPUT_LIMIT)
    required = {"hostname", "port", "password"}
    if protocol == ConsoleType.SSH:
        required.update({"username", "host-key"})
    elif protocol == ConsoleType.RDP:
        required.update({"username", "security", "cert-fingerprints"})
    if args[0] != "args" or not required.issubset(args[1:]):
        raise DesktopProtocolError("guacd thiếu tham số kết nối")

    # Chọn phiên bản tương thích thấp hơn nếu guacd cũ yêu cầu.
    versions = {"VERSION_1_0_0", "VERSION_1_1_0", "VERSION_1_3_0", "VERSION_1_5_0"}
    options = {
        "hostname": relay_host,
        "port": str(relay_port),
        "password": password,
        "disable-copy": "true",
        "disable-paste": "true",
    }
    if protocol == ConsoleType.SSH:
        options.update(
            {"username": "student", "host-key": f"[{relay_host}]:{relay_port} {identity}"}
        )
    elif protocol == ConsoleType.RDP:
        options.update(
            {
                "username": "student",
                "security": "tls",
                "cert-fingerprints": f"sha256:{identity}",
                "disable-audio": "true",
            }
        )
    setup = (
        _encode("size", "1024", "768", "96")
        + _encode("audio")
        + _encode("video")
        + _encode("image", "image/png", "image/jpeg", "image/webp")
        + _encode("timezone", "UTC")
        + _encode(
            "connect", *(options.get(key, key if key in versions else "") for key in args[1:])
        )
    )
    writer.write(setup.encode())
    await writer.drain()
    ready = await _read_instruction(reader, limit=_INPUT_LIMIT)
    if ready[0] != "ready" or len(ready) != 2 or not ready[1]:
        raise DesktopProtocolError("guacd không mở được phiên")


async def _exchange(
    ws: WebSocket, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    send_lock = asyncio.Lock()

    async def send(*fields: str) -> None:
        async with send_lock:
            await ws.send_text(_encode(*fields))

    async def from_guacd() -> None:
        while True:
            fields = await _read_instruction(reader)
            if fields[0] in {"error", "args", "require"}:
                raise DesktopProtocolError("guacd kết thúc phiên")
            await send(*fields)
            if fields[0] == "disconnect":
                return

    async def from_browser() -> None:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                return
            text = message.get("text")
            if text is None:
                raise DesktopProtocolError("Phiên Guacamole cần WebSocket message dạng text")
            fields = await _browser_instruction(text)
            if fields[0] == "":
                if len(fields) != 3 or fields[1] != "ping" or not fields[2].isascii():
                    raise DesktopProtocolError("Thông điệp nội bộ không hợp lệ")
                if not fields[2].isdigit() or len(fields[2]) > 20:
                    raise DesktopProtocolError("Mốc ping không hợp lệ")
                await send(*fields)
            elif _INPUT_ARITY.get(fields[0]) == len(fields) - 1:
                writer.write(_encode(*fields).encode())
                await writer.drain()
            elif fields == ["disconnect"]:
                return
            else:
                raise DesktopProtocolError("Lệnh trình duyệt không thuộc phiên Guacamole")

    await send("", str(uuid4()))
    error = await pump(from_guacd(), from_browser())
    if error is not None and not isinstance(error, WebSocketDisconnect):
        raise error


def _identity(api: DockerExecAPI, container_name: str, protocol: ConsoleType) -> str:
    command = ["/usr/local/bin/desktop-identity"]
    exec_id = api.exec_create(container_name, command, user="1000:1000", stdout=True)["Id"]
    raw = api.exec_start(exec_id).split()
    if protocol == ConsoleType.SSH and len(raw) >= 2 and raw[0] == b"ssh-ed25519":
        if re.fullmatch(rb"[A-Za-z0-9+/]{68}", raw[1]):
            return b" ".join(raw[:2]).decode("ascii")
    if protocol == ConsoleType.RDP and len(raw) == 1:
        if re.fullmatch(rb"(?:[0-9A-Fa-f]{2}:){31}[0-9A-Fa-f]{2}", raw[0]):
            return raw[0].decode("ascii")
    raise DesktopProtocolError("Thiếu định danh console của runtime")


async def serve_desktop(
    ws: WebSocket,
    api: DockerExecAPI,
    container_name: str,
    *,
    guacd_host: str,
    guacd_port: int = 4822,
    password: str,
    protocol: ConsoleType,
) -> None:
    """Chạy phiên; caller đã accept WS, kiểm node và giữ Docker client."""
    async with asyncio.timeout(_SETUP_TIMEOUT):
        identity = (
            ""
            if protocol == ConsoleType.VNC
            else await asyncio.to_thread(_identity, api, container_name, protocol)
        )
        reader, writer = await asyncio.open_connection(
            guacd_host, guacd_port, family=socket.AF_INET
        )
    try:
        bind = writer.get_extra_info("sockname")[0]
        peer = writer.get_extra_info("peername")[0]
        async with open_vnc_relay(
            api,
            container_name,
            bind_address=bind,
            guacd_peer=peer,
            target_port=DESKTOP_PORTS[protocol],
        ) as port:
            async with asyncio.timeout(_SETUP_TIMEOUT):
                await _negotiate(reader, writer, bind, port, password, protocol, identity)
            await _exchange(ws, reader, writer)
    finally:
        writer.close()
        try:
            async with asyncio.timeout(1):
                await writer.wait_closed()
        except TimeoutError:
            writer.transport.abort()
        except ConnectionError:
            pass
