"""Credentials shared by the managed desktop worker and the Guacamole gateway."""

import base64
import hmac

from app.core.config import settings
from orchestrator.topology.schema import ConsoleType


def desktop_password(
    sandbox_id: str, node: str, container_id: str, protocol: ConsoleType = ConsoleType.VNC
) -> str:
    key = settings.desktop_vnc_secret.get_secret_value().encode()
    purpose = "ssh" if protocol == ConsoleType.SSH else "vnc"
    message = f"desktop-{purpose}:{sandbox_id}:{node}:{container_id}".encode()
    length = 32 if protocol == ConsoleType.SSH else 8
    return base64.b32encode(hmac.digest(key, message, "sha256"))[:length].decode("ascii")
