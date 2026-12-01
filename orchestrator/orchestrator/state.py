"""Trạng thái của sandbox sau khi provision.

Engine trả về `SandboxState`; backend serialize (`to_dict`) và lưu vào DB
(bảng sandbox_nodes / sandbox_links) để teardown & hiển thị graph.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class NodeState:
    name: str
    kind: str
    container_id: str
    container_name: str
    pid: int | None = None
    status: str = "created"  # created | running | stopped | error
    interfaces: dict[str, str] = field(default_factory=dict)  # eth1 -> veth host name


@dataclass
class NetworkState:
    name: str
    bridge: str
    members: list[str] = field(default_factory=list)  # "node:iface"


@dataclass
class WireGuardState:
    node: str
    container_id: str
    generation: str
    port: int
    lab_subnet: str
    server_public_key: str
    client_key_tag: str


@dataclass
class SandboxState:
    sandbox_id: str
    nodes: dict[str, NodeState] = field(default_factory=dict)
    networks: dict[str, NetworkState] = field(default_factory=dict)
    provision_seconds: float | None = None
    vpn: WireGuardState | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict | None) -> SandboxState:
        if not data:
            raise ValueError("Missing runtime snapshot")
        return cls(
            sandbox_id=data["sandbox_id"],
            nodes={name: NodeState(**node) for name, node in data["nodes"].items()},
            networks={name: NetworkState(**net) for name, net in data["networks"].items()},
            provision_seconds=data.get("provision_seconds"),
            vpn=WireGuardState(**data["vpn"]) if data.get("vpn") else None,
        )
