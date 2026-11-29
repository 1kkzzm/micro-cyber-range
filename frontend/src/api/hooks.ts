/**
 * React Query hooks — mọi lời gọi API của UI đi qua đây.
 * Hook nào gọi endpoint backend chưa làm sẽ nhận 501; UI hiển thị thông báo TODO.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { api } from "./client";
import type {
  Assignment,
  AssignmentStudent,
  ChallengeStatus,
  IdsAlert,
  Leaderboard,
  Sandbox,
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

export const useUsers = () =>
  useQuery({ queryKey: qk.users, queryFn: () => api<Page<User>>("/users?limit=200") });

export const useScenarios = () =>
  useQuery({ queryKey: qk.scenarios, queryFn: () => api<Page<ScenarioSummary>>("/scenarios") });

export const useScenario = (id?: string) =>
  useQuery({
    queryKey: [...qk.scenarios, id],
    queryFn: () => api<Scenario>(`/scenarios/${id}`),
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
export const useSandboxes = (filters = "") =>
  useQuery({
    queryKey: [...qk.sandboxes, filters],
    queryFn: () => api<Page<Sandbox>>(`/sandboxes${filters ? `?${filters}` : ""}`),
    refetchInterval: (query) => query.state.data?.items.some(
      (sandbox) => transientStatuses.includes(sandbox.status),
    ) ? 2000 : false,
  });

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
      api<Sandbox>("/sandboxes", {
        method: "POST",
        body: typeof value === "string" ? { scenario_id: value } : value,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: qk.sandboxes }),
  });
}

export function useSandboxAction(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: "start" | "stop" | "reset" | "destroy") =>
      action === "destroy"
        ? api(`/sandboxes/${id}`, { method: "DELETE" })
        : api(`/sandboxes/${id}/actions/${action}`, { method: "POST" }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: qk.sandbox(id) });
      void qc.invalidateQueries({ queryKey: qk.sandboxes });
    },
  });
}

export const useNodeAction = (id: string) =>
  useMutation({
    mutationFn: ({ node, action }: { node: string; action: "start" | "stop" | "restart" }) =>
      api(`/sandboxes/${id}/nodes/${node}/actions/${action}`, { method: "POST" }),
  });

export function useSubmitFlag(id: string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (b: { challenge_key: string; flag: string }) =>
      api<SubmitResult>(`/sandboxes/${id}/submissions`, { method: "POST", body: b }),
    onSuccess: async () => {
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
