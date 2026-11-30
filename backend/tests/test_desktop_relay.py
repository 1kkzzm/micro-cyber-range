from __future__ import annotations

import asyncio
import socket
import struct
import threading
from contextlib import suppress

import pytest

from app.services.desktop_relay import open_vnc_relay


class FakeDocker:
    def __init__(self) -> None:
        self.app, self.desktop = socket.socketpair()
        self.desktop.setblocking(False)
        self.created = []
        self.starting = threading.Event()
        self.allow_start = threading.Event()
        self.allow_start.set()

    def exec_create(self, container, cmd, **kwargs):
        self.created.append((container, cmd, kwargs))
        return {"Id": "relay"}

    def exec_start(self, exec_id, **kwargs):
        assert exec_id == "relay"
        assert kwargs == {"socket": True, "tty": False}
        self.starting.set()
        assert self.allow_start.wait(3)
        return self.app


@pytest.fixture
def docker_exec():
    api = FakeDocker()
    try:
        yield api
    finally:
        api.app.close()
        api.desktop.close()


def relay(api):
    return open_vnc_relay(
        api, "cr-a1b2c3-desktop", bind_address="127.0.0.1", guacd_peer="127.0.0.1"
    )


async def test_only_guacd_attaches_and_only_stdout_is_forwarded(docker_exec):
    loop = asyncio.get_running_loop()
    async with asyncio.timeout(4):
        async with relay(docker_exec) as port:
            stray, stray_writer = await asyncio.open_connection(
                "127.0.0.1", port, local_addr=("127.0.0.2", 0)
            )
            with suppress(ConnectionResetError):
                assert await stray.read(1) == b""
            stray_writer.close()
            with suppress(ConnectionResetError):
                await stray_writer.wait_closed()
            assert docker_exec.created == []

            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            writer.write(b"\x00\xff\n")
            await writer.drain()
            assert await loop.sock_recv(docker_exec.desktop, 3) == b"\x00\xff\n"
            with pytest.raises(ConnectionRefusedError):
                await asyncio.open_connection("127.0.0.1", port)

            stderr = b"relay diagnostics"
            output = b"RFB\x00\x01"
            frame = struct.pack("!B3xI", 2, len(stderr)) + stderr
            frame += struct.pack("!B3xI", 1, len(output)) + output
            await loop.sock_sendall(docker_exec.desktop, frame[:3])
            await loop.sock_sendall(docker_exec.desktop, frame[3:])
            assert await reader.readexactly(len(output)) == output
            docker_exec.desktop.shutdown(socket.SHUT_WR)
            assert await reader.read() == b""
            writer.close()
            await writer.wait_closed()
        assert docker_exec.app.fileno() == -1
    assert docker_exec.created == [
        (
            "cr-a1b2c3-desktop",
            ["socat", "-t", "1", "STDIO", "TCP:127.0.0.1:5900,connect-timeout=2"],
            {"stdin": True, "stdout": True, "stderr": True, "tty": False, "user": "1000:1000"},
        )
    ]


async def test_close_during_docker_start_releases_socket(docker_exec):
    docker_exec.allow_start.clear()
    async with asyncio.timeout(4):
        session = relay(docker_exec)
        port = await session.__aenter__()
        reader, writer = await asyncio.open_connection("127.0.0.1", port)
        try:
            assert await asyncio.to_thread(docker_exec.starting.wait, 2)
            closing = asyncio.create_task(session.__aexit__(None, None, None))
            await asyncio.sleep(0)
            assert not closing.done()
        finally:
            docker_exec.allow_start.set()
        await closing
        assert docker_exec.app.fileno() == -1
        assert await reader.read() == b""
        writer.close()
        await writer.wait_closed()


async def test_bind_requires_specific_internal_address(docker_exec):
    with pytest.raises(ValueError, match="địa chỉ bind"):
        async with open_vnc_relay(
            docker_exec, "cr-a1b2c3-desktop", bind_address="0.0.0.0", guacd_peer="127.0.0.1"
        ):
            pytest.fail("unexpected listener")
