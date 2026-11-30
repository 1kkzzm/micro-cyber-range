"""Credentials shared by the managed desktop worker and the Guacamole gateway."""

import base64
import hmac

from app.core.config import settings


def desktop_password(sandbox_id: str, node: str, container_id: str) -> str:
    key = settings.desktop_vnc_secret.get_secret_value().encode()
    message = f"desktop-vnc:{sandbox_id}:{node}:{container_id}".encode()
    # Classic VNC uses eight characters. The listener stays in the node's loopback.
    return base64.b32encode(hmac.digest(key, message, "sha256"))[:8].decode("ascii")
