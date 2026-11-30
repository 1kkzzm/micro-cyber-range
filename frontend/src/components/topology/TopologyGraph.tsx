import cytoscape, { type Core } from "cytoscape";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { TopologyGraph as Graph } from "../../api/types";
import { STATUS_COLOR, toElements } from "./graphStyle";

interface Props {
  graph: Graph;
  /** Cập nhật trạng thái node realtime (từ WS) mà KHÔNG layout lại toàn bộ graph. */
  statusOverrides?: Record<string, string>;
  onSelectNode?: (id: string | null) => void;
  height?: number;
  layoutKey?: string;
  viewportKey?: string;
}

const autoLayout = { name: "cose", animate: false, padding: 30, nodeRepulsion: () => 9000 };

export default function TopologyGraph({
  graph, statusOverrides, onSelectNode, height = 520, layoutKey, viewportKey,
}: Props) {
  const structure = JSON.stringify(toElements(
    graph.nodes.map((node) => ({ ...node, status: "unknown" })),
    graph.edges,
  ));
  const container = useRef<HTMLDivElement>(null);
  const cy = useRef<Core | null>(null);
  const selectRef = useRef(onSelectNode);
  useEffect(() => {
    selectRef.current = onSelectNode;
  }, [onSelectNode]);

  // The renderer caches the container's position even when its size stays the same.
  useLayoutEffect(() => {
    cy.current?.resize();
  }, [viewportKey]);

  // Khởi tạo / dựng lại khi cấu trúc graph đổi
  useEffect(() => {
    if (!container.current) return;
    const instance = cytoscape({
      container: container.current,
      elements: JSON.parse(structure) as ReturnType<typeof toElements>,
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
      layout: autoLayout,
    });
    instance.on("tap", "node", (e) => {
      const id = e.target.id() as string;
      selectRef.current?.(id.startsWith("net:") ? null : id);
    });
    instance.on("tap", (e) => e.target === instance && selectRef.current?.(null));
    if (layoutKey) {
      const key = `cyberrange:layout:${layoutKey}`;
      try {
        const saved = JSON.parse(localStorage.getItem(key) ?? "{}") as Record<string, { x: number; y: number }>;
        instance.batch(() => {
          instance.nodes().forEach((node) => {
            const pos = saved?.[node.id()];
            if (Number.isFinite(pos?.x) && Number.isFinite(pos?.y)) node.position(pos);
          });
        });
        if (Object.keys(saved ?? {}).length) instance.fit(undefined, 30);
      } catch { /* Layout remains usable without browser storage. */ }
      instance.on("dragfree", "node", () => {
        try {
          const positions = instance.nodes().map((node) => [node.id(), node.position()] as const);
          localStorage.setItem(key, JSON.stringify(Object.fromEntries(positions)));
        } catch { /* Browser storage may be unavailable. */ }
      });
    }
    cy.current = instance;
    return () => {
      cy.current = null;
      instance.destroy();
    };
  }, [structure, layoutKey]);

  useEffect(() => {
    const instance = cy.current;
    if (!instance) return;
    instance.batch(() => {
      for (const node of graph.nodes) {
        const status = statusOverrides?.[node.id] ?? node.status ?? "unknown";
        instance.$id(node.id).data({ status, border: STATUS_COLOR[status] ?? STATUS_COLOR.unknown });
      }
    });
  }, [graph.nodes, statusOverrides, structure, layoutKey]);

  const resetLayout = () => {
    try {
      if (layoutKey) localStorage.removeItem(`cyberrange:layout:${layoutKey}`);
    } catch { /* Layout reset still works. */ }
    cy.current?.layout(autoLayout).run();
  };

  return (
    <div className="relative">
      <button type="button" className="btn-ghost absolute right-2 top-2 z-10" onClick={resetLayout}>
        Auto layout
      </button>
      <div ref={container} data-testid="topology-graph"
        className="w-full rounded-lg border border-slate-800 bg-slate-950" style={{ height }} />
      <div className="flex gap-4 px-2 py-1 text-xs text-slate-400">
        <span className="text-green-400">● Running</span>
        <span className="text-amber-300">● Pending</span>
        <span>● Stopped</span>
        <span className="text-rose-300">● Error</span>
      </div>
    </div>
  );
}
