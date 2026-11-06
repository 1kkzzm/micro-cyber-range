"""Quy ước đặt tên tài nguyên kernel/Docker cho mỗi sandbox.

Linux giới hạn tên interface tối đa 15 ký tự (IFNAMSIZ-1), nên dùng id ngắn.
Mọi tài nguyên đều mang prefix + sandbox short-id để:
  1. Không bao giờ đụng nhau giữa 2 sandbox (isolation + không xung đột tên).
  2. `cleanup_orphans` tìm lại được mọi thứ chỉ bằng prefix.

Xem docs/04-network-design.md mục "Naming".
"""

from __future__ import annotations

CONTAINER_PREFIX = "cr"
BRIDGE_PREFIX = "cb"
VETH_HOST_PREFIX = "cv"

LABEL_MANAGED = "cyberrange.managed"
LABEL_SANDBOX = "cyberrange.sandbox"
LABEL_NODE = "cyberrange.node"
LABEL_KIND = "cyberrange.kind"


def short_id(sandbox_id: str) -> str:
    """6 ký tự hex đầu của UUID sandbox (bỏ dấu '-')."""
    sid = sandbox_id.replace("-", "").lower()
    if len(sid) < 6:
        raise ValueError("sandbox_id quá ngắn")
    return sid[:6]


def container_name(sandbox_id: str, node: str) -> str:
    return f"{CONTAINER_PREFIX}-{short_id(sandbox_id)}-{node}"


def bridge_name(sandbox_id: str, net_index: int) -> str:
    """cb + 6 + 2 hex = 10 ký tự. Tối đa 256 network / sandbox."""
    _check_range(net_index, 0xFF)
    name = f"{BRIDGE_PREFIX}{short_id(sandbox_id)}{net_index:02x}"
    assert len(name) <= 15
    return name


def veth_host_name(sandbox_id: str, node_index: int, iface_index: int) -> str:
    """cv + 6 + 2 hex node + 1 hex iface = 11 ký tự."""
    _check_range(node_index, 0xFF)
    _check_range(iface_index, 0xF)
    name = f"{VETH_HOST_PREFIX}{short_id(sandbox_id)}{node_index:02x}{iface_index:x}"
    assert len(name) <= 15
    return name


def labels(sandbox_id: str, node: str | None = None, kind: str | None = None) -> dict[str, str]:
    lb = {LABEL_MANAGED: "true", LABEL_SANDBOX: sandbox_id}
    if node:
        lb[LABEL_NODE] = node
    if kind:
        lb[LABEL_KIND] = kind
    return lb


def _check_range(v: int, hi: int) -> None:
    if not 0 <= v <= hi:
        raise ValueError(f"index {v} ngoài khoảng 0..{hi}")
