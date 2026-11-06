import cytoscape, { type Core } from "cytoscape";
import { useEffect, useRef } from "react";
import type { TopologyGraph as Graph } from "../../api/types";
import { STATUS_COLOR, toElements } from "./graphStyle";

interface Props {
  graph: Graph;
  /** Cập nhật trạng thái node realtime (từ WS) mà KHÔNG layout lại toàn bộ graph. */
  statusOverrides?: Record<string, string>;
  onSelectNode?: (id: string | null) => void;
  height?: number;
}

/**
 * Topology visualizer (Step 5) dùng Cytoscape.js.
 * - Mô hình bipartite: thiết bị <-> segment (network).
 * - Layout `cose` (force-directed); kéo thả node tự do.
 * TODO(LAB): lưu vị trí node đã kéo (localStorage theo scenario) và nút "Auto layout".
 */
export default function TopologyGraph({ graph, statusOverrides, onSelectNode, height = 520 }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const selectRef = useRef(onSelectNode);
  useEffect(() => {
    selectRef.current = onSelectNode;
  }, [onSelectNode]);

  // Khởi tạo / dựng lại khi cấu trúc graph đổi
  useEffect(() => {
    if (!container.current) return;
    const instance = cytoscape({
      container: container.current,
      elements: toElements(graph.nodes, graph.edges),
      wheelSensitivity: 0.2,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "background-color": "data(color)",
            shape: "data(shape)" as never,
            "border-width": 3,
            "border-color": "data(border)",
            color: "#e2e8f0",
            "font-size": 11,
            "text-valign": "bottom",
            "text-margin-y": 4,
            "text-wrap": "wrap",
            width: 38,
            height: 38,
          },
        },
        {
          selector: 'node[kind = "network"]',
          style: { width: 70, height: 22, "border-width": 1, "font-size": 9, "text-valign": "center" },
        },
        { selector: "node:selected", style: { "overlay-color": "#22d3ee", "overlay-opacity": 0.25 } },
        {
          selector: "edge",
          style: {
            width: 2,
            "line-color": "#475569",
            label: "data(label)",
            "font-size": 8,
            color: "#94a3b8",
            "text-rotation": "autorotate",
            "curve-style": "bezier",
          },
        },
      ],
      layout: { name: "cose", animate: false, padding: 30, nodeRepulsion: () => 9000 },
    });
    instance.on("tap", "node", (e) => {
      const id = e.target.id() as string;
      selectRef.current?.(id.startsWith("net:") ? null : id);
    });
    instance.on("tap", (e) => e.target === instance && selectRef.current?.(null));
    cy.current = instance;
    return () => instance.destroy();
  }, [graph]);

  // Patch màu viền theo status (< 1s, không re-layout)
  useEffect(() => {
    if (!cy.current || !statusOverrides) return;
    for (const [id, status] of Object.entries(statusOverrides)) {
      cy.current.$id(id).data({ status, border: STATUS_COLOR[status] ?? STATUS_COLOR.unknown });
    }
  }, [statusOverrides]);

  return (
    <div
      ref={container}
      data-testid="topology-graph"
      className="w-full rounded-lg border border-slate-800 bg-slate-950"
      style={{ height }}
    />
  );
}
