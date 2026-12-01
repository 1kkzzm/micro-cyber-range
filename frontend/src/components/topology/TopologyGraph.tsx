import cytoscape, { type Core, type CoseLayoutOptions } from "cytoscape";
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

const autoLayout: CoseLayoutOptions = {
  name: "cose",
  animate: false,
  fit: false,
  nodeDimensionsIncludeLabels: true,
  idealEdgeLength: () => 58,
  nodeRepulsion: () => 3800,
  stop: ({ cy }) => {
    const nodes = cy.nodes();
    const bounds = nodes.boundingBox({ includeLabels: false });
    if (cy.width() > cy.height() && bounds.h > bounds.w * 1.2) {
      // Keep long topologies readable on wide canvases.
      nodes.positions((node) => {
        const { x, y } = node.position();
        return { x: y, y: -x };
      });
    }
    cy.fit(undefined, 30);
  },
};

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
            "background-color": "#131f2e",
            shape: "round-rectangle",
            color: "#eef4fb",
            "font-size": 13,
            "font-weight": 600,
            "text-valign": "bottom",
            "text-margin-y": 6,
            "text-wrap": "wrap",
            "text-max-width": "120px",
            width: 62,
            height: 49,
          },
        },
        {
          selector: 'node[kind != "network"]',
          style: {
            "background-image": "data(image)",
            "background-width": 54,
            "background-height": 42,
            "border-width": 2,
            "border-color": "data(border)",
          },
        },
        {
          selector: 'node[kind = "network"]',
          style: {
            width: 108,
            height: 34,
            "background-color": "#192a3b",
            "border-width": 1,
            "border-color": "#455b72",
            color: "data(color)",
            "font-size": 11,
            "text-valign": "center",
            "text-max-width": "100px",
            "text-margin-y": 0,
          },
        },
        {
          selector: "node:selected",
          style: { "underlay-color": "#67d7fc", "underlay-opacity": 0.25, "underlay-padding": 5 },
        },
        {
          selector: "edge",
          style: { width: 2, "line-color": "#536880", "curve-style": "bezier" },
        },
        {
          selector: "edge.link-hover, edge:selected",
          style: {
            "line-color": "#93b5d0",
            label: "data(label)",
            "font-size": 11,
            color: "#eef4fb",
            "text-background-color": "#101c29",
            "text-background-opacity": 1,
            "text-background-padding": "3px",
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
    instance.on("mouseover", "edge", (e) => e.target.addClass("link-hover"));
    instance.on("mouseout", "edge", (e) => e.target.removeClass("link-hover"));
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
        className="w-full rounded-lg border border-slate-800 bg-slate-950 bg-[radial-gradient(circle,#233349_0.75px,transparent_0.75px)] [background-size:20px_20px]"
        style={{ height }} />
      <div className="flex flex-wrap gap-x-4 gap-y-1 px-2 py-1 text-xs text-slate-400">
        <span style={{ color: STATUS_COLOR.running }}>● Đang chạy</span>
        <span style={{ color: STATUS_COLOR.pending }}>● Chờ</span>
        <span style={{ color: STATUS_COLOR.stopped }}>● Đã dừng</span>
        <span style={{ color: STATUS_COLOR.error }}>● Lỗi</span>
      </div>
    </div>
  );
}
