import base64
from contextlib import nullcontext
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from pydantic import SecretStr

from app.core.config import settings
from app.db.base import utcnow
from app.db.session import sync_session
from app.models import LabOperation, Sandbox, SandboxStatus
from app.services import routing_policy, sandbox_service, vpn_keys
from app.workers import vpn_runtime
from orchestrator.state import NodeState, SandboxState, WireGuardState
from orchestrator.topology import parse_topology

SAMPLE = Path(__file__).resolve().parents[2] / "topologies/examples/managed-wireguard.yaml"
ENDPOINT = "vpn.example.test"
KEY = base64.b64encode(b"p" * 32).decode()


def test_managed_vpn_requires_owner_only_console_and_one_ipv4_segment():
    fixture = SAMPLE.read_text()
    topology = parse_topology(fixture)
    assert not routing_policy.supports_runtime(topology, network_driver="linux-bridge")
    assert not routing_policy.supports_runtime(
        topology, network_driver="docker", vpn_endpoint=ENDPOINT
    )
    assert routing_policy.supports_runtime(
        topology, network_driver="linux-bridge", vpn_endpoint=ENDPOINT
    )
    assert not routing_policy.supports_runtime(
        topology, network_driver="linux-bridge", vpn_endpoint="10.23.93.50"
    )
    accessible = parse_topology(fixture.replace("student_access: false", "student_access: true"))
    assert not routing_policy.supports_runtime(
        accessible, network_driver="linux-bridge", vpn_endpoint=ENDPOINT
    )


async def test_download_vpn_config_is_owner_only_and_generation_bound(
    client, instructor_headers, student_headers, admin_headers, monkeypatch
):
    monkeypatch.setattr(settings, "vpn_public_host", ENDPOINT)
    monkeypatch.setattr(settings, "vpn_peer_secret", SecretStr("fixture" * 5))
    monkeypatch.setattr(sandbox_service, "dispatch", lambda _: None)

    created = await client.post(
        "/api/v1/scenarios",
        headers=instructor_headers,
        json={"is_published": True, "topology_yaml": SAMPLE.read_text()},
    )
    assert created.status_code == 201, created.text
    scenario_id = created.json()["id"]
    owner = (await client.get("/api/v1/auth/me", headers=student_headers)).json()["id"]
    await client.post(
        "/api/v1/assignments",
        headers=instructor_headers,
        json={"scenario_id": scenario_id, "student_ids": [owner], "due_at": "2028-01-01T00:00:00Z"},
    )
    response = await client.post(
        "/api/v1/sandboxes", headers=student_headers, json={"scenario_id": scenario_id}
    )
    assert response.status_code == 202, response.text
    lab_id = response.json()["id"]
    job_id = UUID(response.json()["job_id"])
    path = f"/api/v1/sandboxes/{lab_id}"
    assert (await client.get(path + "/vpn-config", headers=student_headers)).status_code == 409

    graph = await client.get(path + "/topology", headers=student_headers)
    assert graph.json()["vpn_config_status"] == "pending"
    client_key = vpn_keys.private_key(lab_id, "generation", "client")
    with sync_session() as db:
        lab = db.get(Sandbox, UUID(lab_id))
        lab.status = SandboxStatus.RUNNING
        lab.expires_at = utcnow() + timedelta(hours=1)
        node = next(node for node in lab.nodes if node.name == "vpn")
        node.status = "running"
        node.container_name = "fixture-vpn"
        lab.runtime_state = SandboxState(
            sandbox_id=lab_id,
            nodes={
                "vpn": NodeState("vpn", "vpn", "fixture-id", node.container_name, status="running")
            },
            vpn=WireGuardState(
                "vpn",
                "fixture-id",
                "generation",
                41233,
                "10.23.93.0/24",
                KEY,
                vpn_keys.key_tag(client_key),
            ),
        ).to_dict()
        db.get(LabOperation, job_id).status = "succeeded"

    assert (await client.get(path + "/vpn-config", headers=admin_headers)).status_code == 403
    assert (await client.get(path + "/vpn-config", headers=instructor_headers)).status_code == 403
    viewer = (await client.get(path + "/topology", headers=instructor_headers)).json()
    assert viewer["vpn_config_status"] is None
    ready = await client.get(path + "/vpn-config", headers=student_headers)
    assert ready.status_code == 200
    assert ready.headers["cache-control"] == "no-store"
    assert ready.headers["content-disposition"].endswith('.conf"')
    assert f"PrivateKey = {client_key}" in ready.text
    assert f"Endpoint = {ENDPOINT}:41233" in ready.text
    assert "AllowedIPs = 10.23.93.0/24" in ready.text
    graph = await client.get(path + "/topology", headers=student_headers)
    assert graph.json()["vpn_config_status"] == "ready"
    assert client_key not in graph.text and KEY not in graph.text and "41233" not in graph.text
    assert client_key not in (await client.get(path, headers=student_headers)).text

    monkeypatch.setattr(settings, "vpn_peer_secret", SecretStr("rotated" * 5))
    assert (await client.get(path + "/vpn-config", headers=student_headers)).status_code == 409
    monkeypatch.setattr(settings, "vpn_peer_secret", SecretStr("fixture" * 5))
    with sync_session() as db:
        db.get(Sandbox, UUID(lab_id)).expires_at = utcnow() - timedelta(seconds=5)
    assert (await client.get(path + "/vpn-config", headers=student_headers)).status_code == 409


def test_remove_tunnel_tolerates_empty_link_records(monkeypatch):
    inside = Mock(return_value='[{}, {"ifname":"wg0"}]')
    monkeypatch.setattr(vpn_runtime, "_inside", inside)

    vpn_runtime._remove_tunnel(7)

    inside.assert_called_with(7, "ip", "link", "del", "dev", "wg0")


def test_activation_rolls_back_a_partial_tunnel_if_firewall_fails(monkeypatch):
    monkeypatch.setattr(settings, "vpn_peer_secret", SecretStr("fixture" * 5))
    spec = parse_topology(SAMPLE.read_text()).node("vpn")
    node = NodeState("vpn", "vpn", "fixture-id", "fixture-vpn", pid=123, status="running")
    state = SandboxState("fixture", nodes={node.name: node})
    container = object()
    runtime = SimpleNamespace(exec=Mock(return_value=SimpleNamespace(exit_code=1)))
    remove = Mock()
    inside = Mock()

    monkeypatch.setattr(vpn_runtime, "_owned_node", lambda *_: container)
    monkeypatch.setattr(vpn_runtime, "_pid", lambda _: node.pid)
    monkeypatch.setattr(vpn_runtime, "_pin_netns", lambda *_: nullcontext(7))
    monkeypatch.setattr(vpn_runtime, "_remove_tunnel", remove)
    monkeypatch.setattr(vpn_runtime, "_inside", inside)
    monkeypatch.setattr(vpn_runtime, "_run", Mock(return_value=KEY))

    with pytest.raises(RuntimeError, match="firewall did not apply"):
        vpn_runtime.activate(runtime, state, spec)

    assert state.vpn is None
    assert [entry.args for entry in remove.call_args_list] == [(7,), (7,)]
    assert not any(entry.args[1:4] == ("ip", "link", "set") for entry in inside.call_args_list)
