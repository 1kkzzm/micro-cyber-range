import type { GraphEdge, GraphNode } from "../../api/types";

/** Màu & hình theo loại node — dùng chung cho graph và legend. */
export const KIND_STYLE: Record<string, { color: string; shape: string; icon: string }> = {
  router: { color: "#5ab4f2", shape: "round-rectangle", icon: "R" },
  host: { color: "#8fd07a", shape: "ellipse", icon: "H" },
  server: { color: "#a69cf5", shape: "round-rectangle", icon: "S" },
  attacker: { color: "#f07f86", shape: "diamond", icon: "A" },
  ids: { color: "#f0c056", shape: "hexagon", icon: "I" },
  traffic: { color: "#8b92a3", shape: "ellipse", icon: "T" },
  desktop: { color: "#c79bf0", shape: "round-rectangle", icon: "D" },
  network: { color: "#3a4150", shape: "barrel", icon: "" },
};

export const STATUS_COLOR: Record<string, string> = {
  running: "#4cc38a",
  up: "#4cc38a",
  created: "#e5b94a",
  pending: "#e5b94a",
  stopped: "#6f7787",
  error: "#ef6b73",
  unknown: "#4b5263",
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
