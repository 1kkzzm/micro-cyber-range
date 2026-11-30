"""Recover only the client key for a committed WireGuard generation."""

import base64
import hashlib
import hmac

from app.core.config import settings
from app.models import Sandbox, SandboxStatus
from app.services.lab_operations import is_expired
from orchestrator.state import SandboxState, WireGuardState
from orchestrator.topology.schema import NodeKind
from orchestrator.wireguard import MANAGED_PEER_IPV4, render_client_config


def private_key(sandbox_id: str, generation: str, role: str) -> str:
    secret = settings.vpn_peer_secret.get_secret_value().encode()
    value = bytearray(
        hmac.digest(secret, f"wireguard:{sandbox_id}:{generation}:{role}".encode(), "sha256")
    )
    value[0] &= 248
    value[31] = (value[31] & 127) | 64
    return base64.b64encode(value).decode("ascii")


def key_tag(key: str) -> str:
    return hashlib.sha256(key.encode("ascii")).hexdigest()


def client_config(sandbox_id: str, vpn: WireGuardState) -> str:
    key = private_key(sandbox_id, vpn.generation, "client")
    if not hmac.compare_digest(key_tag(key), vpn.client_key_tag):
        raise ValueError("WireGuard credential generation is no longer active")
    return render_client_config(
        client_private_key=key,
        server_public_key=vpn.server_public_key,
        peer_ipv4=MANAGED_PEER_IPV4,
        lab_subnet=vpn.lab_subnet,
        endpoint_host=settings.vpn_public_host,
        endpoint_port=vpn.port,
    )


def ready_state(sandbox: Sandbox) -> WireGuardState | None:
    if (
        not settings.vpn_enabled
        or sandbox.status != SandboxStatus.RUNNING
        or is_expired(sandbox.expires_at)
        or not sandbox.runtime_state
        or not sandbox.runtime_state.get("vpn")
    ):
        return None
    try:
        state = SandboxState.from_dict(sandbox.runtime_state)
    except (KeyError, TypeError, ValueError):
        return None
    vpn = state.vpn
    if vpn is None or state.sandbox_id != str(sandbox.id):
        return None
    runtime = state.nodes.get(vpn.node)
    if runtime is None or runtime.container_id != vpn.container_id or runtime.status != "running":
        return None
    if not any(
        node.name == vpn.node
        and node.kind == NodeKind.VPN
        and node.status == "running"
        and node.container_name == runtime.container_name
        for node in sandbox.nodes
    ):
        return None
    return vpn
