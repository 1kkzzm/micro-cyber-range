import cytoscape, { type Core } from "cytoscape";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { TopologyGraph as Graph } from "../../api/types";
import { LayoutGrid, Network } from "lucide-react";
import { KIND_STYLE, STATUS_COLOR, toElements } from "./graphStyle";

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
            color: "#d7dae2",
            "font-family": "ui-sans-serif, system-ui, sans-serif",
            "text-background-color": "#12151c",
            "text-background-opacity": 0.75,
            "text-background-padding": "2px",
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
          style: {
            width: 70,
            height: 22,
            "border-width": 1,
            "font-size": 9,
            "text-valign": "center",
            "text-background-opacity": 0,
          },
        },
        { selector: "node:selected", style: { "overlay-color": "#5ab4f2", "overlay-opacity": 0.25 } },
        {
          selector: "edge",
          style: {
            width: 2,
            "line-color": "#4b5263",
            label: "data(label)",
            "font-size": 8,
            color: "#8b92a3",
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

  const kinds = [...new Set(graph.nodes.map((node) => node.kind))].filter(
    (kind) => KIND_STYLE[kind] && kind !== "network",
  );

  return (
    <section className="card card-flush" aria-label="Network topology">
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-2.5">
        <h2 className="panel-title">
          <Network size={16} aria-hidden="true" /> Topology
        </h2>
        <button type="button" className="btn-ghost btn-sm" onClick={resetLayout}>
          <LayoutGrid size={14} aria-hidden="true" /> Auto layout
        </button>
      </div>
      <div ref={container} data-testid="topology-graph" className="graph-canvas w-full" style={{ height }} />
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1 border-t border-line px-4 py-2 text-xs text-muted">
        <ul className="flex flex-wrap items-center gap-x-4 gap-y-1" aria-label="Node status legend">
          {LEGEND.map(({ label, status }) => (
            <li key={label} className="flex items-center gap-1.5">
              <span
                aria-hidden="true"
                className="inline-block size-2.5 rounded-full border-2 bg-transparent"
                style={{ borderColor: STATUS_COLOR[status] }}
              />
              {label}
            </li>
          ))}
        </ul>
        {kinds.length > 0 && (
          <ul className="flex flex-wrap items-center gap-x-4 gap-y-1" aria-label="Node type legend">
            {kinds.map((kind) => (
              <li key={kind} className="flex items-center gap-1.5">
                <span
                  aria-hidden="true"
                  className="inline-block size-2.5 rounded-sm"
                  style={{ background: KIND_STYLE[kind].color }}
                />
                {kind}
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

const LEGEND = [
  { label: "Running", status: "running" },
  { label: "Pending", status: "pending" },
  { label: "Stopped", status: "stopped" },
  { label: "Error", status: "error" },
];
