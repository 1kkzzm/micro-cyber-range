/**
 * React Query hooks — mọi lời gọi API của UI đi qua đây.
 * Hook nào gọi endpoint backend chưa làm sẽ nhận 501; UI hiển thị thông báo TODO.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect } from "react";
import { api, apiResponse } from "./client";
import type {
  Assignment,
  AssignmentStudent,
  ChallengeStatus,
  IdsAlert,
  Leaderboard,
  Sandbox,
  SandboxAccepted,
  SandboxOperation,
  SandboxOperationAccepted,
  Scenario,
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
};

export const useAlerts = (id: string) =>
  useQuery({
    queryKey: ["alerts", id],
    queryFn: () => api<Page<IdsAlert>>(`/sandboxes/${id}/alerts?limit=25`),
    refetchInterval: 5000,
  });

export const useMe = (enabled = true) =>
  useQuery({ queryKey: qk.me, queryFn: () => api<User>("/auth/me"), enabled });

export const useUsers = (offset = 0) =>
  useQuery({
    queryKey: [...qk.users, offset],
    queryFn: () => api<Page<User>>(`/users?limit=200&offset=${offset}`),
  });

export const useScenarios = (offset = 0) =>
  useQuery({
    queryKey: [...qk.scenarios, offset],
    queryFn: () => api<Page<ScenarioSummary>>(offset ? `/scenarios?offset=${offset}` : "/scenarios"),
  });

export async function loadScenarioRevision(id: string) {
  const { data, headers } = await apiResponse<Scenario>(`/scenarios/${id}`);
  const etag = headers.get("ETag");
  if (!etag) throw new Error("Không đọc được ETag của scenario");
  return { scenario: data, etag };
}

export const useScenario = (id?: string) =>
  useQuery({
    queryKey: [...qk.scenarios, id],
    queryFn: () => loadScenarioRevision(id!),
    enabled: Boolean(id),
  });

export const useAssignments = (scenario?: string) =>
  useQuery({
    queryKey: ["assignments", scenario],
    queryFn: () => api<Assignment[]>(`/assignments${scenario ? `?scenario_id=${scenario}` : ""}`),
  });

export const useAssignmentStudents = (q: string) =>
  useQuery({
    queryKey: ["assignment-students", q],
    queryFn: () => api<Page<AssignmentStudent>>(`/assignments/students?q=${encodeURIComponent(q)}`),
  });

const transientStatuses = ["pending", "provisioning", "stopping", "resetting", "destroying"];
export const useSandboxes = (filters = "", offset = 0) => {
  const params = new URLSearchParams(filters);
  if (offset) params.set("offset", String(offset));
  const search = params.toString();
  return useQuery({
    queryKey: [...qk.sandboxes, search],
    queryFn: () => api<Page<Sandbox>>(search ? `/sandboxes?${search}` : "/sandboxes"),
    refetchInterval: (query) => query.state.data?.items.some(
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
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.sandboxes }),
  });
}

function useLabAction<T>(
  sandboxId: string, submit: (input: T) => Promise<SandboxOperationAccepted>,
) {
  const qc = useQueryClient();
  const invalidate = useCallback(() => {
    void qc.invalidateQueries({ queryKey: qk.sandbox(sandboxId) });
    void qc.invalidateQueries({ queryKey: qk.sandboxes });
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
  return { ...mutation, tracking, operation: query.data, trackingError: query.error };
}

export function useSandboxAction(id: string) {
  return useLabAction(id, (action: "start" | "stop" | "reset" | "destroy") =>
    action === "destroy"
      ? api<SandboxOperationAccepted>(`/sandboxes/${id}`, { method: "DELETE" })
      : api<SandboxOperationAccepted>(`/sandboxes/${id}/actions/${action}`, { method: "POST" }),
  );
}

export const useNodeAction = (id: string) =>
  useLabAction(id, ({ node, action }: { node: string; action: "start" | "stop" | "restart" }) =>
    api<SandboxOperationAccepted>(`/sandboxes/${id}/nodes/${encodeURIComponent(node)}/actions/${action}`, { method: "POST" }),
  );

export function useSubmitFlag(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { challenge_key: string; flag: string }) =>
      api<SubmitResult>(`/sandboxes/${id}/submissions`, { method: "POST", body: b }),
    onSuccess: async (result) => {
      if (!result.correct && !result.already_solved) return;
      await Promise.all([
        qc.invalidateQueries({ queryKey: qk.challenges(id) }),
        qc.invalidateQueries({ queryKey: ["scoreboard"] }),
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
