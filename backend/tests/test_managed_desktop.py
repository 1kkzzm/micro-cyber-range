from pathlib import Path

import pytest
from pydantic import SecretStr
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.main import app
from app.services import desktop_access, routing_policy, ws_ticket
from orchestrator.topology import parse_topology
from tests.test_ws_auth import _sandbox, _user

EXAMPLE = Path(__file__).resolve().parents[2] / "topologies/examples/managed-desktop.yaml"


def test_desktop_policy_requires_enabled_linux_bridge_and_vnc():
    topology = parse_topology(EXAMPLE.read_text())
    assert not routing_policy.supports_runtime(topology, network_driver="linux-bridge")
    assert not routing_policy.supports_runtime(
        topology, network_driver="docker", desktop_enabled=True
    )
    assert routing_policy.supports_runtime(
        topology, network_driver="linux-bridge", desktop_enabled=True
    )
    shell = parse_topology(EXAMPLE.read_text().replace("type: vnc", "type: shell"))
    assert not routing_policy.supports_runtime(
        shell, network_driver="linux-bridge", desktop_enabled=True
    )


def test_desktop_password_is_bound_to_sandbox_node_and_container(monkeypatch):
    monkeypatch.setattr(settings, "desktop_vnc_secret", SecretStr("fixture" * 5))
    password = desktop_access.desktop_password("lab-a", "desk-a", "container-1")
    assert len(password) == 8 and password.isascii() and password.isalnum()
    assert password == desktop_access.desktop_password("lab-a", "desk-a", "container-1")
    assert password != desktop_access.desktop_password("lab-b", "desk-a", "container-1")
    assert password != desktop_access.desktop_password("lab-a", "desk-b", "container-1")
    assert password != desktop_access.desktop_password("lab-a", "desk-a", "container-2")


async def test_desktop_scope_reuses_one_time_ticket_and_sandbox_membership(monkeypatch):
    monkeypatch.setattr(settings, "desktop_vnc_secret", SecretStr("fixture" * 5))
    owner = await _user("desktop-owner")
    outsider = await _user("desktop-outsider")
    lab = await _sandbox(owner)
    denied = await ws_ticket.issue(outsider.id)
    origin = f"/ws/sandboxes/{lab.id}/nodes/desk-a/desktop"
    owner_ticket = await ws_ticket.issue(owner.id)
    tc = TestClient(app)
    for ticket, code in [(denied, 4403), (owner_ticket, 4404), (owner_ticket, 4401)]:
        with tc.websocket_connect(f"{origin}?ticket={ticket}", subprotocols=["guacamole"]) as ws:
            assert ws.accepted_subprotocol == "guacamole"
            with pytest.raises(WebSocketDisconnect) as error:
                ws.receive_text()
            assert error.value.code == code
