from __future__ import annotations

import asyncio
from uuid import UUID

import pytest

from app.services.desktop_session import (
    DesktopProtocolError,
    _browser_instruction,
    _encode,
    _exchange,
    _negotiate,
    _read_instruction,
)
from orchestrator.topology.schema import ConsoleType


def source(*instructions: str) -> asyncio.StreamReader:
    reader = asyncio.StreamReader()
    reader.feed_data("".join(instructions).encode("utf-8"))
    return reader


class Writer:
    def __init__(self):
        self.data = bytearray()
        self.flushed = asyncio.Event()

    def write(self, data):
        self.data.extend(data)

    async def drain(self):
        self.flushed.set()


class Browser:
    def __init__(self):
        self.input = asyncio.Queue()
        self.output = asyncio.Queue()

    async def send_text(self, text):
        self.output.put_nowait(text)

    async def receive(self):
        return await self.input.get()

    def send(self, text):
        self.input.put_nowait({"type": "websocket.receive", "text": text})


async def test_unicode_length_keeps_delimiters_and_following_instruction():
    reader = source(_encode("label", "đ😀.;,"), _encode("sync", "12"))
    assert await _read_instruction(reader) == ["label", "đ😀.;,"]
    assert await _read_instruction(reader) == ["sync", "12"]


@pytest.mark.parametrize("wire", ["4.sync,3.1;", "4.sync,1.1;3.nop;", "9999999.key;"])
async def test_browser_rejects_truncated_combined_or_oversized_instruction(wire):
    with pytest.raises(DesktopProtocolError):
        await _browser_instruction(wire)


async def test_guacd_handshake_uses_only_fixed_protocol_relay_and_server_options():
    guacd = source(
        _encode("args", "VERSION_1_5_0", "password", "hostname", "port", "reverse-connect"),
        _encode("ready", "fixture"),
    )
    writer = Writer()
    await _negotiate(guacd, writer, "127.0.0.1", 8123, "fixture-value")
    instructions = source(writer.data.decode())
    assert await _read_instruction(instructions) == ["select", "vnc"]
    for operation in ("size", "audio", "video", "image", "timezone"):
        assert (await _read_instruction(instructions))[0] == operation
    assert await _read_instruction(instructions) == [
        "connect",
        "VERSION_1_5_0",
        "fixture-value",
        "127.0.0.1",
        "8123",
        "",
    ]


@pytest.mark.parametrize(
    ("protocol", "arguments", "expected"),
    [
        (ConsoleType.SSH, ("host-key",), ("[127.0.0.1]:8123 fixture-pin",)),
        (
            ConsoleType.RDP,
            ("security", "cert-fingerprints", "ignore-cert"),
            ("tls", "sha256:fixture-pin", ""),
        ),
    ],
)
async def test_guacd_pins_managed_console_identity(protocol, arguments, expected):
    guacd = source(
        _encode("args", "hostname", "port", "username", "password", *arguments),
        _encode("ready", "fixture"),
    )
    writer = Writer()
    await _negotiate(guacd, writer, "127.0.0.1", 8123, "fixture-pass", protocol, "fixture-pin")
    instructions = source(writer.data.decode())
    assert await _read_instruction(instructions) == ["select", protocol]
    for _ in range(5):
        await _read_instruction(instructions)
    assert await _read_instruction(instructions) == [
        "connect",
        "127.0.0.1",
        "8123",
        "student",
        "fixture-pass",
        *expected,
    ]


async def test_tunnel_keeps_ping_local_and_forwards_browser_input_in_order():
    browser = Browser()
    writer = Writer()
    guacd = source(_encode("size", "0", "1024", "768"))
    async with asyncio.timeout(2):
        session = asyncio.create_task(_exchange(browser, guacd, writer))
        instruction = await _browser_instruction(await browser.output.get())
        assert instruction[0] == "" and UUID(instruction[1])
        assert await browser.output.get() == _encode("size", "0", "1024", "768")
        ping = _encode("", "ping", "12345")
        browser.send(ping)
        assert await browser.output.get() == ping
        ack = _encode("ack", "0", "OK", "0")
        key = _encode("key", "65", "1")
        browser.send(ack)
        browser.send(key)
        await writer.flushed.wait()
        assert writer.data.decode() == ack + key
        browser.input.put_nowait({"type": "websocket.disconnect"})
        await session


async def test_browser_cannot_change_connection_parameters():
    browser = Browser()
    writer = Writer()
    browser.send(_encode("connect", "another-host"))
    async with asyncio.timeout(2):
        with pytest.raises(DesktopProtocolError):
            await _exchange(browser, source(), writer)
    assert not writer.data


async def test_guacd_error_details_are_not_forwarded_to_browser():
    browser = Browser()
    async with asyncio.timeout(2):
        with pytest.raises(DesktopProtocolError, match="kết thúc phiên"):
            await _exchange(
                browser, source(_encode("error", "upstream sensitive detail", "512")), Writer()
            )
    assert browser.output.qsize() == 1  # UUID của tunnel
