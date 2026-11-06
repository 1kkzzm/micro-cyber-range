"""Topology (DSL) -> graph JSON cho Cytoscape.js.

Mô hình bipartite: mỗi node thiết bị và mỗi network (segment) đều là một vertex;
cạnh nối thiết bị <-> segment. Cách này vẽ được cả LAN nhiều thành viên lẫn p2p.
"""

from __future__ import annotations

from app.schemas.sandbox import GraphEdge, GraphNode, TopologyGraph
from orchestrator.topology.schema import Topology


def topology_to_graph(
    topo: Topology,
    node_status: dict[str, str] | None = None,
    *,
    hide_restricted: bool = False,
) -> TopologyGraph:
    node_status = node_status or {}
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []

    for net in topo.networks:
        nodes.append(
            GraphNode(
                id=f"net:{net.name}",
                label=f"{net.name}\n{net.subnet or ''}".strip(),
                kind="network",
                status="up",
                console="none",
                accessible=False,
            )
        )

    for n in topo.nodes:
        # Node student_access=false vẫn được vẽ (student cần thấy topology)
        # nhưng accessible=False -> UI ẩn nút mở console.
        nodes.append(
            GraphNode(
                id=n.name,
                label=n.name,
                kind=n.kind.value,
                status=node_status.get(n.name, "unknown"),
                interfaces=[i.model_dump() for i in n.interfaces],
                console=n.console.type.value,
                accessible=n.student_access or not hide_restricted,
            )
        )
        for i in n.interfaces:
            edges.append(
                GraphEdge(
                    id=f"{n.name}:{i.name}",
                    source=n.name,
                    target=f"net:{i.network}",
                    label=f"{i.name} {i.ip or ''}".strip(),
                )
            )
    return TopologyGraph(nodes=nodes, edges=edges)
