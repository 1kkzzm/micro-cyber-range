import type { GraphEdge, GraphNode } from "../../api/types";

export const KIND_STYLE: Record<string, { color: string }> = {
  router: { color: "#67d7fc" },
  host: { color: "#9bdfb0" },
  server: { color: "#a8b5ff" },
  attacker: { color: "#f8a291" },
  ids: { color: "#f9cc79" },
  traffic: { color: "#a7bace" },
  desktop: { color: "#d3aefa" },
  vm: { color: "#9ec9fb" },
  vpn: { color: "#73dfd3" },
  network: { color: "#b1c4da" },
};

export const STATUS_COLOR: Record<string, string> = {
  running: "#74e4ca",
  up: "#74e4ca",
  created: "#ffaf00",
  pending: "#ffaf00",
  stopped: "#6d7d99",
  error: "#ff4d4f",
  unknown: "#324158",
};

/** GraphNode/GraphEdge (API) -> elements của Cytoscape. */
export function toElements(nodes: GraphNode[], edges: GraphEdge[]) {
  return [
    ...nodes.map((n) => {
      const kind = Object.hasOwn(KIND_STYLE, n.kind) ? n.kind : "host";
      return {
        group: "nodes" as const,
        data: {
          id: n.id,
          label: n.label,
          kind: n.kind,
          status: n.status ?? "unknown",
          color: KIND_STYLE[kind].color,
          image: kind === "network" ? "" : `${import.meta.env.BASE_URL}topology-devices/${kind}.png`,
          border: STATUS_COLOR[n.status ?? "unknown"] ?? STATUS_COLOR.unknown,
        },
      };
    }),
    ...edges.map((e) => ({
      group: "edges" as const,
      data: { id: e.id, source: e.source, target: e.target, label: e.label ?? "" },
    })),
  ];
}
