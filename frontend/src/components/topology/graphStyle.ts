import type { GraphEdge, GraphNode } from "../../api/types";

/** Màu & hình theo loại node — dùng chung cho graph và legend. */
export const KIND_STYLE: Record<string, { color: string; shape: string; icon: string }> = {
  router: { color: "#22d3ee", shape: "round-rectangle", icon: "R" },
  host: { color: "#a3e635", shape: "ellipse", icon: "H" },
  server: { color: "#818cf8", shape: "round-rectangle", icon: "S" },
  attacker: { color: "#f43f5e", shape: "diamond", icon: "A" },
  ids: { color: "#fbbf24", shape: "hexagon", icon: "I" },
  traffic: { color: "#94a3b8", shape: "ellipse", icon: "T" },
  desktop: { color: "#c084fc", shape: "round-rectangle", icon: "D" },
  network: { color: "#334155", shape: "barrel", icon: "" },
};

export const STATUS_COLOR: Record<string, string> = {
  running: "#22c55e",
  up: "#22c55e",
  created: "#eab308",
  pending: "#eab308",
  stopped: "#64748b",
  error: "#ef4444",
  unknown: "#475569",
};

/** GraphNode/GraphEdge (API) -> elements của Cytoscape. */
export function toElements(nodes: GraphNode[], edges: GraphEdge[]) {
  return [
    ...nodes.map((n) => ({
      group: "nodes" as const,
      data: {
        id: n.id,
        label: n.label,
        kind: n.kind,
        status: n.status ?? "unknown",
        color: (KIND_STYLE[n.kind] ?? KIND_STYLE.host).color,
        shape: (KIND_STYLE[n.kind] ?? KIND_STYLE.host).shape,
        border: STATUS_COLOR[n.status ?? "unknown"] ?? STATUS_COLOR.unknown,
      },
    })),
    ...edges.map((e) => ({
      group: "edges" as const,
      data: { id: e.id, source: e.source, target: e.target, label: e.label ?? "" },
    })),
  ];
}
