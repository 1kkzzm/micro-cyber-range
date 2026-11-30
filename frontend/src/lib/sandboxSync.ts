import { useCallback, useReducer } from "react";
import { isGuacamoleConsole, type Sandbox, type SandboxEvent, type TopologyGraph } from "../api/types";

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
  status?: Sandbox["status"];
  revision?: number;
  snapshotRevision?: number;
  stepOrder?: number;
  runtimeGeneration?: string | null;
  graph?: TopologyGraph;
  desktopEpochs: ReadonlyMap<string, number>;
  pendingNodeStatuses: ReadonlyMap<string, string> | null;
}

type LifecycleSnapshot = Pick<Sandbox, "status" | "runtime_generation" | "provision_seconds" | "lifecycle_revision">;

const MAX_LOG_ENTRIES = 100;
export const MAX_PENDING_NODES = 500;

export function resetForSandbox(sandboxId: string): SandboxSyncState {
  return {
    sandboxId,
    statuses: {},
    provision: { phase: "idle" },
    log: [],
    destroyed: false,
    desktopEpochs: new Map(),
    pendingNodeStatuses: new Map(),
  };
}

export function snapshotMatchesSandbox(graph: TopologyGraph, sandboxId: string): boolean {
  return graph.sandbox_id == null || graph.sandbox_id === sandboxId;
}

export function markSnapshotRequested(state: SandboxSyncState): SandboxSyncState {
  return { ...state, pendingNodeStatuses: new Map() };
}

function provisionFor(state: SandboxSyncState, snapshot: LifecycleSnapshot): ProvisionState {
  const { status, lifecycle_revision, provision_seconds } = snapshot;
  if (status === "pending" || status === "provisioning" || status === "resetting") {
    return lifecycle_revision === state.revision && state.provision.phase === "running"
      ? state.provision : { phase: "running" };
  }
  if (status === "error") return { phase: "failed" };
  if (status === "running" && provision_seconds != null) {
    return { phase: "done", seconds: provision_seconds };
  }
  return { phase: "idle" };
}

function reconcileLifecycle(state: SandboxSyncState, snapshot: LifecycleSnapshot): SandboxSyncState {
  const revision = snapshot.lifecycle_revision ?? 0;
  if (revision < (state.revision ?? 0) || (state.destroyed && snapshot.status !== "destroyed")) return state;
  return {
    ...state,
    revision,
    stepOrder: revision === state.revision ? state.stepOrder : undefined,
    provision: provisionFor(state, snapshot),
    status: snapshot.status,
    destroyed: state.destroyed || snapshot.status === "destroyed",
    runtimeGeneration: snapshot.runtime_generation,
  };
}

export function reconcileSnapshot(state: SandboxSyncState, graph: TopologyGraph): SandboxSyncState {
  if (!snapshotMatchesSandbox(graph, state.sandboxId)) return state;
  if (state.destroyed && graph.sandbox_status && graph.sandbox_status !== "destroyed") return state;

  const revision = graph.lifecycle_revision ?? undefined;
  if ((revision ?? 0) < (state.revision ?? 0)) return state;
  const updated = revision !== undefined && graph.sandbox_status
    ? reconcileLifecycle(state, {
      status: graph.sandbox_status,
      lifecycle_revision: revision,
      runtime_generation: graph.runtime_generation,
      provision_seconds: graph.provision_seconds ?? null,
    })
    : state;
  const destroyed = state.destroyed || graph.sandbox_status === "destroyed";
  const statuses = new Map<string, string>();
  const desktopEpochs = new Map(state.desktopEpochs);
  for (const node of graph.nodes) {
    const pending = revision === undefined && !destroyed ? state.pendingNodeStatuses?.get(node.id) : undefined;
    const status = pending ?? node.status;
    if (status) statuses.set(node.id, status);
    if (isGuacamoleConsole(node.console) && status !== "running" && state.statuses[node.id] === "running") {
      desktopEpochs.set(node.id, (desktopEpochs.get(node.id) ?? 0) + 1);
    }
  }

  return {
    ...updated,
    graph,
    snapshotRevision: revision,
    destroyed,
    statuses: Object.fromEntries(statuses),
    desktopEpochs,
    pendingNodeStatuses: null,
  };
}

export function isLifecycleEvent(event: SandboxEvent) {
  return event.type === "sandbox.status" || event.type === "sandbox.destroyed" ||
    event.type === "node.status" || event.type.startsWith("provision.");
}

export function applySandboxEvent(state: SandboxSyncState, event: SandboxEvent): SandboxSyncState {
  const revision = event.lifecycle_revision;
  const lifecycle = isLifecycleEvent(event);
  if (lifecycle) {
    if (revision !== undefined && (!Number.isSafeInteger(revision) || revision < 0)) return state;
    if ((revision ?? 0) < (state.revision ?? 0)) return state;
    if (state.destroyed && (event.type !== "sandbox.status" || event.status !== "destroyed")) return state;
    if (revision !== undefined && event.type === "provision.step"
      && (!Number.isSafeInteger(event.step_order) || (event.step_order ?? 0) <= 0)) return state;
    if (revision !== undefined && revision === state.revision) {
      if (event.type === "node.status" && revision === state.snapshotRevision) return state;
      if (event.type === "provision.step") {
        if ((event.step_order ?? 0) <= (state.stepOrder ?? 0)) return state;
      } else if (state.log.some((previous) => previous.lifecycle_revision === revision
        && previous.type === event.type
        && (previous.type !== "node.status" || (event.type === "node.status" && previous.node === event.node)))) {
        return state;
      }
    }
  }
  const next = { ...state, log: [event, ...state.log].slice(0, MAX_LOG_ENTRIES) };
  if (lifecycle && revision !== undefined && revision !== state.revision) {
    next.revision = revision;
    next.stepOrder = undefined;
  }

  switch (event.type) {
    case "sandbox.status":
      return { ...reconcileLifecycle(state, event), log: next.log };
    case "node.status": {
      if (state.destroyed) break;
      next.statuses = { ...state.statuses, [event.node]: event.status };
      if (event.status !== "running" && state.graph?.nodes.some(
        (node) => node.id === event.node && isGuacamoleConsole(node.console),
      )) {
        const epochs = new Map(state.desktopEpochs);
        epochs.set(event.node, (epochs.get(event.node) ?? 0) + 1);
        next.desktopEpochs = epochs;
      }
      if (revision === undefined && state.pendingNodeStatuses) {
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
      next.stepOrder = event.step_order;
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
      next.status = "destroyed";
      next.pendingNodeStatuses = null;
      break;
  }

  return next;
}

type SyncAction =
  | { type: "mark_requested" }
  | { type: "reconcile"; graph: TopologyGraph }
  | { type: "reconcile_lifecycle"; snapshot: LifecycleSnapshot }
  | { type: "event"; event: SandboxEvent };

function syncReducer(state: SandboxSyncState, action: SyncAction): SandboxSyncState {
  switch (action.type) {
    case "mark_requested":
      return markSnapshotRequested(state);
    case "reconcile":
      return reconcileSnapshot(state, action.graph);
    case "reconcile_lifecycle":
      return reconcileLifecycle(state, action.snapshot);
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
  const reconcileStatus = useCallback(
    (snapshot: LifecycleSnapshot) => dispatch({ type: "reconcile_lifecycle", snapshot }),
    [],
  );
  return { state, markRequested, reconcile, handleEvent, reconcileStatus };
}
