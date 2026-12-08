/**
 * Alias type từ schema.d.ts (sinh tự động bằng `npm run gen:api` từ docs/api/openapi.json).
 * KHÔNG sửa tay schema.d.ts — đổi backend schema rồi chạy lại `make openapi && npm run gen:api`.
 */
import type { components } from "./schema";

type S = components["schemas"];

export type Role = S["UserRole"];
export type User = S["UserOut"];
export type AccessToken = S["AccessToken"];
export type ScenarioSummary = S["ScenarioSummary"];
export type Scenario = S["ScenarioOut"];
export type LearningProgress = S["LearningProgress"];
export type ChallengeCatalog = S["ChallengeCatalog"];
export type LearningChallenge = S["LearningChallenge"];
export type LearningTopic = S["LearningTopic"];
export type LearningLabEntry = S["LearningLabEntry"];
export type Assignment = S["AssignmentOut"];
export type AssignmentStudent = S["AssignmentStudent"];
export type ValidationResult = S["ValidationResult"];
export type Sandbox = S["SandboxOut"];

export function isGuacamoleConsole(console?: string): boolean {
  return console === "vnc" || console === "ssh" || console === "rdp";
}
export type SandboxAccepted = S["SandboxAccepted"];
export type SandboxOperation = S["SandboxOperationOut"];
export type SandboxOperationAccepted = S["SandboxOperationAccepted"];
export type SandboxStatus = S["SandboxStatus"];
export type TopologyGraph = S["TopologyGraph"];
export type GraphNode = S["GraphNode"];
export type GraphEdge = S["GraphEdge"];
export type ChallengeStatus = S["ChallengeStatus"];
export type SubmitResult = S["SubmitResult"];
export type Leaderboard = S["Leaderboard"];
export type AttackCatalogItem = S["AttackCatalogItem"];
export type AttackRun = S["AttackRunOut"];
export type JobAccepted = S["JobAccepted"];
export type TrafficProfile = S["TrafficProfile"];
export type IdsAlert = S["IdsAlertOut"];

/** Round-based blue-team state (defense labs); mirrored from schemas/activity.py. */
export interface DefenseRound {
  round_no: number;
  status: "running" | "finished" | "failed";
  started_at: string;
  finished_at: string | null;
  sla_passed: boolean | null;
  defense_passed: boolean | null;
  points: number;
  detail: string;
}

export interface DefenseStatus {
  enabled: boolean;
  rounds: number;
  round_seconds: number;
  points_sla: number;
  points_defense: number;
  total_points: number;
  history: DefenseRound[];
}

/** Event đẩy qua WS /ws/sandboxes/{id}/events (xem docs/07-api.md mục WebSocket). */
export type SandboxEvent = (
  | { type: "node.status"; node: string; status: string; ts: string }
  | { type: "provision.step"; step: string; count?: number; step_order?: number; ts: string }
  | { type: "provision.done"; seconds: number; ts: string }
  | { type: "provision.failed"; ts: string }
  | { type: "attack.output"; run_id: string; line: string; ts: string }
  | { type: "attack.finished"; run_id: string; exit_code: number; ts: string }
  | { type: "campaign.started"; attacks: string[]; ts: string }
  | { type: "defense.round_started"; round: number; rounds: number; seconds: number; attacks: string[]; ts: string }
  | { type: "defense.round_finished"; round: number; sla: boolean; defense: boolean; points: number; ts: string }
  | { type: "check.result"; challenge: string; passed: boolean; ts: string }
  | { type: "challenge.solved"; challenge: string; ts: string }
  | { type: "ids.alert"; signature: string; src_ip: string; dest_ip: string; ts: string }
  | { type: "sandbox.destroyed"; ts: string }
  | {
    type: "sandbox.status";
    status: Sandbox["status"];
    lifecycle_revision: number;
    runtime_generation: string | null;
    provision_seconds: number | null;
    ts: string;
  }
) & { lifecycle_revision?: number };
