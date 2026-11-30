import { useCallback, useReducer } from "react";
import type { SandboxEvent, TopologyGraph } from "../api/types";

export interface ProvisionState {
  phase: "idle" | "running" | "done" | "failed";
  step?: string;
  count?: number;
  seconds?: number;
}

export interface SandboxSyncState {
  sandboxId: string;
  statuses: Record<string, string>;
  provision: ProvisionState;
  log: SandboxEvent[];
  destroyed: boolean;
  pendingNodeStatuses: ReadonlyMap<string, string> | null;
}

const MAX_LOG_ENTRIES = 100;
export const MAX_PENDING_NODES = 500;

export function resetForSandbox(sandboxId: string): SandboxSyncState {
  return {
    sandboxId,
    statuses: {},
    provision: { phase: "idle" },
    log: [],
    destroyed: false,
    pendingNodeStatuses: new Map(),
  };
}

export function snapshotMatchesSandbox(graph: TopologyGraph, sandboxId: string): boolean {
  return graph.sandbox_id == null || graph.sandbox_id === sandboxId;
}

export function markSnapshotRequested(state: SandboxSyncState): SandboxSyncState {
  return { ...state, pendingNodeStatuses: new Map() };
}

export function reconcileSnapshot(state: SandboxSyncState, graph: TopologyGraph): SandboxSyncState {
  if (!snapshotMatchesSandbox(graph, state.sandboxId)) return state;
  if (state.destroyed && graph.sandbox_status && graph.sandbox_status !== "destroyed") return state;

  const destroyed = state.destroyed || graph.sandbox_status === "destroyed";
  const statuses = new Map<string, string>();
  for (const node of graph.nodes) {
    const status = destroyed ? node.status : state.pendingNodeStatuses?.get(node.id) ?? node.status;
    if (status) statuses.set(node.id, status);
  }

  return {
    ...state,
    destroyed,
    statuses: Object.fromEntries(statuses),
    pendingNodeStatuses: null,
  };
}

export function applySandboxEvent(state: SandboxSyncState, event: SandboxEvent): SandboxSyncState {
  const next = { ...state, log: [event, ...state.log].slice(0, MAX_LOG_ENTRIES) };

  switch (event.type) {
    case "node.status": {
      if (state.destroyed) break;
      next.statuses = { ...state.statuses, [event.node]: event.status };
      if (state.pendingNodeStatuses) {
        // Giữ trạng thái gần nhất cho từng node trong lượt lấy snapshot.
        const pending = new Map(state.pendingNodeStatuses);
        pending.delete(event.node);
        pending.set(event.node, event.status);
        if (pending.size > MAX_PENDING_NODES) {
          const oldest = pending.keys().next();
          if (!oldest.done) pending.delete(oldest.value);
        }
        next.pendingNodeStatuses = pending;
      }
      break;
    }
    case "provision.step":
      next.provision = { phase: "running", step: event.step, count: event.count };
      break;
    case "provision.done":
      next.provision = { phase: "done", seconds: event.seconds };
      break;
    case "provision.failed":
      next.provision = { phase: "failed" };
      break;
    case "sandbox.destroyed":
      next.destroyed = true;
      next.pendingNodeStatuses = null;
      break;
  }

  return next;
}

type SyncAction =
  | { type: "mark_requested" }
  | { type: "reconcile"; graph: TopologyGraph }
  | { type: "event"; event: SandboxEvent };

function syncReducer(state: SandboxSyncState, action: SyncAction): SandboxSyncState {
  switch (action.type) {
    case "mark_requested":
      return markSnapshotRequested(state);
    case "reconcile":
      return reconcileSnapshot(state, action.graph);
    case "event":
      return applySandboxEvent(state, action.event);
  }
}

/** LabWorkspace được mount riêng theo sandboxId. */
export function useSandboxSync(sandboxId: string) {
  const [state, dispatch] = useReducer(syncReducer, sandboxId, resetForSandbox);
  const markRequested = useCallback(() => dispatch({ type: "mark_requested" }), []);
  const reconcile = useCallback(
    (graph: TopologyGraph) => dispatch({ type: "reconcile", graph }),
    [],
  );
  const handleEvent = useCallback((event: SandboxEvent) => dispatch({ type: "event", event }), []);
  return { state, markRequested, reconcile, handleEvent };
}
