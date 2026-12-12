import cytoscape, { type Core, type CoseLayoutOptions } from "cytoscape";
import { useEffect, useLayoutEffect, useRef } from "react";
import type { TopologyGraph as Graph } from "../../api/types";
import { LayoutGrid, Maximize2, Network, ZoomIn, ZoomOut } from "lucide-react";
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
  }, [height, viewportKey]);

  // Keep all nodes in view when the console changes the height of the canvas.
  useLayoutEffect(() => {
    cy.current?.fit(undefined, 30);
  }, [height]);

  // Khởi tạo / dựng lại khi cấu trúc graph đổi
  useEffect(() => {
    if (!container.current) return;
    const elements = JSON.parse(structure) as ReturnType<typeof toElements>;
    const key = layoutKey ? `cyberrange:layout:${layoutKey}` : null;
    let saved: Record<string, { x: number; y: number }> | null = null;
    if (key) {
      try {
        const raw = JSON.parse(localStorage.getItem(key) ?? "{}") as Record<string, { x: number; y: number }>;
        const nodeIds = elements.filter((el) => el.group === "nodes").map((el) => el.data.id);
        if (
          nodeIds.length > 0
          && nodeIds.every((id) => Number.isFinite(raw?.[id]?.x) && Number.isFinite(raw?.[id]?.y))
        ) {
          saved = raw;
        }
      } catch { /* Layout remains usable without browser storage. */ }
    }
    const instance = cytoscape({
      container: container.current,
      elements,
      maxZoom: elements.length === 1 ? 1.75 : 5,
      wheelSensitivity: 0.2,
      style: [
        {
          selector: "node",
          style: {
            label: "data(label)",
            "background-color": "#141d2b",
            shape: "round-rectangle",
            color: "#f1f5f9",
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
            "background-color": "#1a2332",
            "border-width": 1,
            "border-color": "#324158",
            color: "data(color)",
            "font-size": 11,
            "text-valign": "center",
            "text-max-width": "100px",
            "text-margin-y": 0,
          },
        },
        {
          selector: "node:selected",
          style: { "underlay-color": "#74e4ca", "underlay-opacity": 0.2, "underlay-padding": 5 },
        },
        {
          selector: "edge",
          style: { width: 2, "line-color": "#324158", "curve-style": "bezier" },
        },
        {
          selector: "edge.link-hover, edge:selected",
          style: {
            "line-color": "#a4b1cd",
            label: "data(label)",
            "font-size": 11,
            color: "#f1f5f9",
            "text-background-color": "#101720",
            "text-background-opacity": 1,
            "text-background-padding": "3px",
          },
        },
      ],
      layout: saved
        ? {
            name: "preset",
            positions: saved,
            fit: true,
            padding: 30,
          }
        : autoLayout,
    });
    instance.on("tap", "node", (e) => {
      const id = e.target.id() as string;
      selectRef.current?.(id.startsWith("net:") ? null : id);
    });
    instance.on("tap", (e) => e.target === instance && selectRef.current?.(null));
    instance.on("mouseover", "edge", (e) => e.target.addClass("link-hover"));
    instance.on("mouseout", "edge", (e) => e.target.removeClass("link-hover"));
    if (key) {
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

  const adjustZoom = (factor: number) => {
    const instance = cy.current;
    if (!instance) return;
    instance.zoom({
      level: instance.zoom() * factor,
      renderedPosition: { x: instance.width() / 2, y: instance.height() / 2 },
    });
  };

  const fitView = () => {
    cy.current?.fit(undefined, 30);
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
        <div className="flex items-center gap-1">
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label="Zoom out topology"
            title="Zoom out"
            onClick={() => adjustZoom(0.8)}
          >
            <ZoomOut size={14} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label="Zoom in topology"
            title="Zoom in"
            onClick={() => adjustZoom(1.25)}
          >
            <ZoomIn size={14} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="btn-ghost btn-sm"
            aria-label="Fit topology to view"
            title="Fit view"
            onClick={fitView}
          >
            <Maximize2 size={14} aria-hidden="true" />
          </button>
          <button type="button" className="btn-ghost btn-sm" onClick={resetLayout}>
            <LayoutGrid size={14} aria-hidden="true" /> Auto layout
          </button>
        </div>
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
