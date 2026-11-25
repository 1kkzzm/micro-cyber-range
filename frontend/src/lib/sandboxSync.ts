import { useCallback, useEffect, useReducer, useRef } from "react";
import type { SandboxEvent, TopologyGraph } from "../api/types";

export type ProvisionPhase = "idle" | "running" | "done" | "failed";

export interface ProvisionState {
  phase: ProvisionPhase;
  step?: string;
  count?: number;
  seconds?: number;
}

export interface PendingNodeEvent {
  node: string;
  status: string;
  tsMs: number;
}

export interface SandboxSyncState {
  sandboxId: string;
  statuses: Record<string, string>;
  provision: ProvisionState;
  log: SandboxEvent[];
  destroyed: boolean;
  lastEventLatencyMs: number | null;
  snapshotSeq: number;
  awaitingSnapshot: boolean;
  snapshotRequestedAtMs: number | null;
  pendingNodeEvents: PendingNodeEvent[];
}

const MAX_LOG_ENTRIES = 100;
export const MAX_PENDING_NODE_EVENTS = 500;

/** Khởi tạo / reset toàn bộ state đồng bộ cho một sandboxId mới. */
export function resetForSandbox(sandboxId: string): SandboxSyncState {
  return {
    sandboxId,
    statuses: {},
    provision: { phase: "idle" },
    log: [],
    destroyed: false,
    lastEventLatencyMs: null,
    snapshotSeq: 0,
    awaitingSnapshot: true,
    snapshotRequestedAtMs: null,
    pendingNodeEvents: [],
  };
}

/**
 * Đánh dấu bắt đầu một lượt lấy snapshot REST (khi WS mở lần đầu hoặc reconnect).
 * Mọi node.status đến trong lúc request đang bay sẽ được đệm vào pendingNodeEvents.
 */
export function markSnapshotRequested(
  state: SandboxSyncState,
  nowMs = Date.now(),
): SandboxSyncState {
  return {
    ...state,
    snapshotSeq: state.snapshotSeq + 1,
    awaitingSnapshot: true,
    snapshotRequestedAtMs: nowMs,
    pendingNodeEvents: [],
  };
}

/**
 * Hợp nhất snapshot REST TopologyGraph với các event WS đã đệm.
 * Bỏ qua nếu snapshot thuộc sandbox khác hoặc không khớp seq yêu cầu.
 */
export function reconcileSnapshot(
  state: SandboxSyncState,
  graph: TopologyGraph,
  opts?: { seq?: number; fetchedAtMs?: number },
): SandboxSyncState {
  if (
    graph.sandbox_id !== undefined &&
    graph.sandbox_id !== null &&
    graph.sandbox_id !== state.sandboxId
  ) {
    return state;
  }
  if (opts?.seq !== undefined && opts.seq !== state.snapshotSeq) {
    return state;
  }

  const nextStatuses: Record<string, string> = {};
  for (const node of graph.nodes) {
    if (node.status) {
      nextStatuses[node.id] = node.status;
    }
  }

  // Áp đè các event node.status đến trong lúc snapshot đang fetch hoặc có ts mới hơn snapshot.
  const fetchedAtMs = opts?.fetchedAtMs ?? state.snapshotRequestedAtMs;
  for (const ev of state.pendingNodeEvents) {
    if (state.awaitingSnapshot || fetchedAtMs === null || ev.tsMs >= fetchedAtMs) {
      nextStatuses[ev.node] = ev.status;
    }
  }

  return {
    ...state,
    statuses: nextStatuses,
    awaitingSnapshot: false,
    pendingNodeEvents: [],
  };
}

/** Áp dụng một SandboxEvent từ WS vào state hiện tại và ghi nhận độ trễ event. */
export function applySandboxEvent(
  state: SandboxSyncState,
  event: SandboxEvent,
  nowMs = Date.now(),
): SandboxSyncState {
  const perfStart = performance.now();
  const parsedTs = Date.parse(event.ts);
  const log = [event, ...state.log].slice(0, MAX_LOG_ENTRIES);

  let statuses = state.statuses;
  let provision = state.provision;
  let destroyed = state.destroyed;
  let pendingNodeEvents = state.pendingNodeEvents;

  switch (event.type) {
    case "node.status": {
      statuses = { ...state.statuses, [event.node]: event.status };
      const tsMs = Number.isFinite(parsedTs) ? parsedTs : nowMs;
      if (state.awaitingSnapshot) {
        const nextPending = [
          ...state.pendingNodeEvents,
          { node: event.node, status: event.status, tsMs },
        ];
        pendingNodeEvents =
          nextPending.length > MAX_PENDING_NODE_EVENTS
            ? nextPending.slice(-MAX_PENDING_NODE_EVENTS)
            : nextPending;
      }
      break;
    }
    case "provision.step":
      provision = { phase: "running", step: event.step, count: event.count };
      break;
    case "provision.done":
      provision = { phase: "done", seconds: event.seconds };
      break;
    case "provision.failed":
      provision = { phase: "failed" };
      break;
    case "sandbox.destroyed":
      destroyed = true;
      break;
  }

  const lastEventLatencyMs = Number.isFinite(parsedTs)
    ? Math.max(0, Math.round(nowMs - parsedTs))
    : Math.max(0, Math.round(performance.now() - perfStart));

  return {
    ...state,
    statuses,
    provision,
    log,
    destroyed,
    lastEventLatencyMs,
    pendingNodeEvents,
  };
}

type SyncAction =
  | { type: "reset"; sandboxId: string }
  | { type: "mark_requested"; nowMs: number }
  | { type: "reconcile"; graph: TopologyGraph; fetchedAtMs?: number }
  | { type: "event"; event: SandboxEvent; nowMs: number };

function syncReducer(state: SandboxSyncState, action: SyncAction): SandboxSyncState {
  switch (action.type) {
    case "reset":
      return resetForSandbox(action.sandboxId);
    case "mark_requested":
      return markSnapshotRequested(state, action.nowMs);
    case "reconcile":
      return reconcileSnapshot(state, action.graph, { fetchedAtMs: action.fetchedAtMs });
    case "event":
      return applySandboxEvent(state, action.event, action.nowMs);
  }
}

/** Hook quản lý đồng bộ snapshot REST + luồng event WS cho một sandbox. */
export function useSandboxSync(sandboxId: string) {
  const [state, dispatch] = useReducer(syncReducer, sandboxId, resetForSandbox);
  const prevSandboxIdRef = useRef(sandboxId);

  useEffect(() => {
    if (prevSandboxIdRef.current === sandboxId) return;
    prevSandboxIdRef.current = sandboxId;
    dispatch({ type: "reset", sandboxId });
  }, [sandboxId]);

  const markRequested = useCallback(() => {
    dispatch({ type: "mark_requested", nowMs: Date.now() });
  }, []);

  const reconcile = useCallback((graph: TopologyGraph, fetchedAtMs?: number) => {
    dispatch({ type: "reconcile", graph, fetchedAtMs });
  }, []);

  const handleEvent = useCallback((event: SandboxEvent) => {
    dispatch({ type: "event", event, nowMs: Date.now() });
  }, []);

  return { state, markRequested, reconcile, handleEvent };
}
