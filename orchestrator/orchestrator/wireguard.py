"""Render the client side of one sandbox WireGuard peer."""

import base64
import re
from ipaddress import IPv4Address, IPv4Network

_DNS_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")
MANAGED_SERVER_IPV4 = "10.99.0.1"
MANAGED_PEER_IPV4 = "10.99.0.2"


def _validate_key(key: str, field: str) -> None:
    try:
        decoded = base64.b64decode(key, validate=True) if len(key) == 44 else b""
    except ValueError:
        decoded = b""
    if len(decoded) != 32 or not any(decoded) or base64.b64encode(decoded).decode("ascii") != key:
        raise ValueError(f"{field} phải là khóa WireGuard hợp lệ")


def validate_endpoint(host: str, lab: IPv4Network) -> None:
    try:
        address = IPv4Address(host)
    except ValueError:
        name = host.removesuffix(".")
        labels = name.split(".")
        if (
            len(name) > 253
            or not all(_DNS_LABEL.fullmatch(label) for label in labels)
            or not labels[-1][0].isalpha()
        ):
            raise ValueError("Endpoint phải là IPv4 hoặc hostname") from None
    else:
        if address.packed[0] in (0, 127) or address.packed[0] >= 224 or address in lab:
            raise ValueError("Endpoint phải là IPv4 unicast ngoài subnet lab")


def render_client_config(
    *,
    client_private_key: str,
    server_public_key: str,
    peer_ipv4: str,
    lab_subnet: str,
    endpoint_host: str,
    endpoint_port: int,
) -> str:
    """Format a client profile using the peer and subnet already configured by the worker."""
    _validate_key(client_private_key, "Client private key")
    _validate_key(server_public_key, "Server public key")
    try:
        peer = IPv4Address(peer_ipv4)
        lab = IPv4Network(lab_subnet)
    except ValueError:
        raise ValueError("Peer và subnet lab phải dùng IPv4 hợp lệ") from None
    if peer.packed[0] in (0, 127) or peer.packed[0] >= 224:
        raise ValueError("Peer phải là một IPv4 unicast")
    if not lab.prefixlen or str(lab) != lab_subnet:
        raise ValueError("Subnet lab phải là một IPv4 CIDR cụ thể")
    if peer in lab:
        raise ValueError("IPv4 của peer phải nằm ngoài subnet lab")
    if type(endpoint_port) is not int or not 1 <= endpoint_port <= 65535:
        raise ValueError("Cổng UDP phải trong khoảng 1–65535")
    validate_endpoint(endpoint_host, lab)

    return (
        "[Interface]\n"
        f"PrivateKey = {client_private_key}\n"
        f"Address = {peer}/32\n"
        "\n[Peer]\n"
        f"PublicKey = {server_public_key}\n"
        f"Endpoint = {endpoint_host}:{endpoint_port}\n"
        f"AllowedIPs = {lab}\n"
        "PersistentKeepalive = 25\n"
    )
