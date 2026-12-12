/**
 * React Query hooks — mọi lời gọi API của UI đi qua đây.
 * Hook nào gọi endpoint backend chưa làm sẽ nhận 501; UI hiển thị thông báo TODO.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef } from "react";
import { api, apiResponse } from "./client";
import { useEventStream } from "../lib/ws";
import type {
  AccessToken,
  Assignment,
  AssignmentStudent,
  AuditLog,
  ChallengeStatus,
  ChallengeCatalog,
  ChangePasswordRequest,
  IdsAlert,
  JobAccepted,
  Leaderboard,
  LearningLabEntry,
  LearningProgress,
  LearningTopic,
  Sandbox,
  SandboxAccepted,
  SandboxOperation,
  SandboxOperationAccepted,
  Scenario,
  ScenarioProgress,
  ScenarioSummary,
  SubmitResult,
  TopologyGraph,
  User,
  ValidationResult,
} from "./types";

type Page<T> = { items: T[]; total: number; limit: number; offset: number };

export const qk = {
  me: ["me"] as const,
  users: ["users"] as const,
  scenarios: ["scenarios"] as const,
  sandboxes: ["sandboxes"] as const,
  sandbox: (id: string) => ["sandbox", id] as const,
  topology: (id: string) => ["topology", id] as const,
  challenges: (id: string) => ["challenges", id] as const,
  scoreboard: (scenarioId?: string) => ["scoreboard", scenarioId] as const,
  learning: ["learning"] as const,
};

export function useLearningUpdates(enabled = true) {
  const qc = useQueryClient();
  const refresh = () => { void qc.invalidateQueries({ queryKey: qk.learning }); };
  useEventStream(enabled ? "/ws/scoreboard" : null, (event) => {
    if (event.type === "score.updated") refresh();
  }, { onReady: refresh });
}

export const useLearningProgress = (enabled: boolean) =>
  useQuery({
    queryKey: [...qk.learning, "progress"],
    queryFn: () => api<LearningProgress>("/learning/progress"),
    enabled,
    refetchOnWindowFocus: true,
  });

export const useChallengeCatalog = (search: string) =>
  useQuery({
    queryKey: [...qk.learning, "catalog", search],
    queryFn: ({ signal }) => api<ChallengeCatalog>(`/challenges?${search}`, { signal }),
    refetchOnWindowFocus: true,
  });

export const useLearningPath = () =>
  useQuery({
    queryKey: [...qk.learning, "path"],
    queryFn: () => api<LearningTopic[]>("/learning/path"),
    refetchOnWindowFocus: true,
  });

export const useLearningLabEntry = (id: string) =>
  useQuery({
    queryKey: [...qk.learning, "entry", id],
    queryFn: ({ signal }) => api<LearningLabEntry>(`/learning/labs/${id}`, { signal }),
    enabled: Boolean(id),
    refetchOnMount: "always",
    refetchOnWindowFocus: true,
    refetchInterval: ({ state }) => state.data?.action === "waiting" ? 2000 : false,
  });

export const useAlerts = (id: string) =>
  useQuery({
    queryKey: ["alerts", id],
    queryFn: () => api<Page<IdsAlert>>(`/sandboxes/${id}/alerts?limit=25`),
    refetchInterval: 5000,
  });

export const useMe = (enabled = true) =>
  useQuery({ queryKey: qk.me, queryFn: () => api<User>("/auth/me"), enabled });

export const useUsers = (q: string, offset: number) =>
  useQuery({
    queryKey: [...qk.users, q, offset],
    queryFn: () => api<Page<User>>(`/users?${new URLSearchParams({ q, offset: String(offset) })}`),
  });

export function useScenarios(live = false, offset = 0, q = "") {
  const params = new URLSearchParams();
  if (offset) params.set("offset", String(offset));
  if (q) params.set("q", q);
  const key = offset ? [...qk.scenarios, offset] : qk.scenarios;
  return useQuery({
    queryKey: q ? [...key, { q }] : key,
    queryFn: ({ signal }) => api<Page<ScenarioSummary>>(
      params.size ? `/scenarios?${params}` : "/scenarios", { signal }
    ),
    refetchInterval: live ? 30_000 : false,
    refetchOnWindowFocus: live,
  });
}

export async function loadScenarioRevision(id: string) {
  const { data, headers } = await apiResponse<Scenario>(`/scenarios/${id}`);
  const etag = headers.get("ETag");
  if (!etag) throw new Error("Could not read the scenario ETag");
  return { scenario: data, etag };
}

export const useScenario = (id?: string) =>
  useQuery({
    queryKey: [...qk.scenarios, id],
    queryFn: () => loadScenarioRevision(id!),
    enabled: Boolean(id),
  });

export const useAssignments = (scenario: string) =>
  useQuery({
    queryKey: ["assignments", scenario],
    queryFn: ({ signal }) => api<Assignment[]>(`/assignments?scenario_id=${scenario}`, { signal }),
    refetchOnWindowFocus: true,
  });

export const useAssignmentStudents = (q: string) =>
  useQuery({
    queryKey: ["assignment-students", q],
    queryFn: () => api<Page<AssignmentStudent>>(`/assignments/students?q=${encodeURIComponent(q)}`),
  });

const transientStatuses = ["pending", "provisioning", "stopping", "resetting", "destroying"];
export const useSandboxes = (filters = "", offset = 0) => {
  const params = new URLSearchParams(filters);
  if (offset > 0) params.set("offset", String(offset));
  const query = params.toString();
  return useQuery({
    queryKey: offset > 0 ? [...qk.sandboxes, filters, offset] : [...qk.sandboxes, filters],
    queryFn: ({ signal }) => api<Page<Sandbox>>(`/sandboxes${query ? `?${query}` : ""}`, { signal }),
    refetchOnWindowFocus: true,
    refetchInterval: (queryState) => queryState.state.data?.items.some(
      (sandbox) => transientStatuses.includes(sandbox.status),
    ) ? 2000 : false,
  });
};

export const useSandbox = (id: string) =>
  useQuery({
    queryKey: qk.sandbox(id),
    queryFn: () => api<Sandbox>(`/sandboxes/${id}`),
    refetchInterval: (query) => transientStatuses.includes(query.state.data?.status ?? "") ? 2000 : false,
  });

export function useTopology(id: string) {
  const qc = useQueryClient();
  const topology = useQuery({
    queryKey: qk.topology(id),
    queryFn: () => api<TopologyGraph>(`/sandboxes/${id}/topology`),
  });
  const { refetch } = topology;
  const refetchSnapshot = useCallback(async () => {
    // TanStack Query can reuse an in-flight fetch when it has no cached data yet.
    await qc.cancelQueries({ queryKey: qk.topology(id), exact: true });
    return refetch();
  }, [id, qc, refetch]);
  return { ...topology, refetchSnapshot };
}

export const useChallenges = (id: string) =>
  useQuery({
    queryKey: qk.challenges(id),
    queryFn: () => api<ChallengeStatus[]>(`/sandboxes/${id}/challenges`),
  });

export const useScoreboard = (scenarioId?: string) =>
  useQuery({
    queryKey: qk.scoreboard(scenarioId),
    queryFn: () => api<Leaderboard>(`/scoreboard${scenarioId ? `?scenario_id=${scenarioId}` : ""}`),
  });

export function useCreateSandbox() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (value: string | { scenario_id: string; owner_id?: string }) =>
      api<SandboxAccepted>("/sandboxes", {
        method: "POST",
        body: typeof value === "string" ? { scenario_id: value } : value,
      }),
    onSuccess: () => Promise.all([
      qc.invalidateQueries({ queryKey: qk.sandboxes }),
      qc.invalidateQueries({ queryKey: qk.learning }),
    ]),
  });
}

function useLabAction<T>(
  sandboxId: string, submit: (input: T) => Promise<SandboxOperationAccepted>, revision?: number,
) {
  const qc = useQueryClient();
  const invalidate = useCallback(() => {
    void qc.invalidateQueries({ queryKey: qk.sandbox(sandboxId) });
    void qc.invalidateQueries({ queryKey: qk.sandboxes });
    void qc.invalidateQueries({ queryKey: qk.learning });
  }, [qc, sandboxId]);
  const mutation = useMutation({ mutationFn: submit, onSuccess: invalidate });
  const jobId = mutation.data?.job_id;
  const query = useQuery({
    queryKey: ["sandbox-operation", sandboxId, jobId],
    queryFn: () => api<SandboxOperation>(`/sandboxes/${sandboxId}/operations/${jobId}`),
    enabled: Boolean(jobId),
    refetchInterval: ({ state }) =>
      state.data && !["queued", "running"].includes(state.data.status) ? false : 1500,
    retry: 1,
  });
  const operationStatus = query.data?.status;
  useEffect(() => {
    if (!operationStatus || ["queued", "running"].includes(operationStatus)) return;
    invalidate();
    void qc.invalidateQueries({ queryKey: qk.topology(sandboxId) });
  }, [invalidate, operationStatus, jobId, qc, sandboxId]);
  const tracking = Boolean(jobId && (!operationStatus || ["queued", "running"].includes(operationStatus)));
  const previousRevision = useRef(revision);
  const { refetch: refetchOperation } = query;
  useEffect(() => {
    const changed = revision !== previousRevision.current;
    previousRevision.current = revision;
    if (changed && tracking) void refetchOperation();
  }, [refetchOperation, revision, tracking]);
  return { ...mutation, tracking, operation: query.data, trackingError: query.error };
}

export function useSandboxAction(id: string) {
  return useLabAction(id, (action: "start" | "stop" | "reset" | "destroy") =>
    action === "destroy"
      ? api<SandboxOperationAccepted>(`/sandboxes/${id}`, { method: "DELETE" })
      : api<SandboxOperationAccepted>(`/sandboxes/${id}/actions/${action}`, { method: "POST" }),
  );
}

export const useNodeAction = (id: string, revision?: number) =>
  useLabAction(id, ({ node, action }: { node: string; action: "start" | "stop" | "restart" }) =>
    api<SandboxOperationAccepted>(`/sandboxes/${id}/nodes/${encodeURIComponent(node)}/actions/${action}`, { method: "POST" }), revision,
  );

export function useSubmitChallenge(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { challenge_key: string; flag?: string }) =>
      api<SubmitResult>(`/sandboxes/${id}/${body.flag === undefined ? "grade" : "submissions"}`, {
        method: "POST",
        body,
      }),
    onSuccess: async () => {
      await Promise.all([
        qc.invalidateQueries({ queryKey: qk.challenges(id) }),
        qc.invalidateQueries({ queryKey: ["scoreboard"] }),
        qc.invalidateQueries({ queryKey: qk.learning }),
      ]);
    },
  });
}

export const useValidateYaml = () =>
  useMutation({
    mutationFn: (yaml: string) =>
      api<ValidationResult>("/scenarios/validate", { method: "POST", body: yaml }),
  });

export const usePreviewYaml = () =>
  useMutation({
    mutationFn: (yaml: string) =>
      api<TopologyGraph>("/scenarios/preview", { method: "POST", body: yaml }),
  });

export const useRunAttack = (id: string) =>
  useMutation({
    mutationFn: (key: string) =>
      api(`/sandboxes/${id}/attacks/${key}/run`, { method: "POST", body: { args_override: {} } }),
  });

export const useRunCampaign = (id: string) =>
  useMutation({
    mutationFn: () => api<JobAccepted>(`/sandboxes/${id}/campaign/run`, { method: "POST" }),
  });

export function useRunChecks(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<JobAccepted>(`/sandboxes/${id}/checks/run`, { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.challenges(id) });
    },
  });
}

export const useChangePassword = () =>
  useMutation({
    mutationFn: (body: ChangePasswordRequest) =>
      api<AccessToken>("/auth/change-password", { method: "POST", body }),
  });

export const useAuditLogPage = (params: {
  actionPrefix?: string;
  q?: string;
  limit?: number;
  offset?: number;
}) => {
  const qs = new URLSearchParams();
  if (params.actionPrefix) qs.set("action_prefix", params.actionPrefix);
  if (params.q?.trim()) qs.set("q", params.q.trim());
  qs.set("limit", String(params.limit ?? 50));
  if (params.offset) qs.set("offset", String(params.offset));
  const query = qs.toString();
  return useQuery({
    queryKey: ["admin", "audit", query],
    queryFn: ({ signal }) => api<Page<AuditLog>>(`/admin/audit/page?${query}`, { signal }),
  });
};

export const useScenarioProgress = (scenarioId?: string) =>
  useQuery({
    queryKey: [...qk.scenarios, scenarioId, "progress"],
    queryFn: ({ signal }) => api<ScenarioProgress>(`/scenarios/${scenarioId}/progress`, { signal }),
    enabled: Boolean(scenarioId),
  });
