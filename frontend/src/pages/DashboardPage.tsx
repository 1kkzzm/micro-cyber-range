import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen, Calendar, Flame, Play, RefreshCw, Server, SquareArrowOutUpRight, Target, TrendingUp, Trophy,
} from "lucide-react";
import { useCallback, useEffect } from "react";
import { Link, useNavigate } from "react-router";
import {
  qk, useAssignments, useCreateSandbox, useLearningPath, useLearningProgress, useLearningUpdates,
  useSandboxAction, useSandboxes, useScenarios, useScoreboard,
} from "../api/hooks";
import type { Sandbox, SandboxEvent } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import LabCategories from "../components/layout/LabCategories";
import TablePagination from "../components/TablePagination";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import StatusBadge from "../components/ui/StatusBadge";
import ProvisionBanner from "../components/topology/ProvisionBanner";
import { groupLearningChallenges } from "../lib/groupLearningChallenges";
import { LAB_CATEGORIES, useLabCategoryFilter } from "../lib/labCategories";
import { useSandboxSync } from "../lib/sandboxSync";
import { useSandboxEvents } from "../lib/ws";
import { useAuth } from "../store/auth";

const TIERS = [
  { min: 300, name: "Expert" },
  { min: 150, name: "Advanced" },
  { min: 50, name: "Intermediate" },
  { min: 0, name: "Beginner" },
] as const;

function tierFor(points: number) {
  return TIERS.find((tier) => points >= tier.min)?.name ?? "Beginner";
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("") || "?";
}

export default function DashboardPage() {
  const user = useAuth((s) => s.user);
  const isStudent = user?.role === "student";
  const { category, offset, setOffset } = useLabCategoryFilter();
  const progress = useLearningProgress(Boolean(user));
  const path = useLearningPath();
  const scoreboard = useScoreboard();
  useLearningUpdates(Boolean(user));
  const labProgress = new Map(progress.data?.labs.map((lab) => [lab.scenario_id, lab]));
  const qc = useQueryClient();
  const filters = user ? `owner_id=${user.id}` : "";
  const scenarios = useScenarios(isStudent, isStudent ? offset : 0, isStudent ? category : undefined);
  const sandboxes = useSandboxes(filters);
  // Destroyed sandboxes are history only: hide them from the student dashboard.
  const liveSandboxes = sandboxes.data?.items.filter((s) => s.status !== "destroyed");
  const assignments = useAssignments(undefined, isStudent);
  const navigate = useNavigate();
  const create = useCreateSandbox();
  const { refetch } = sandboxes;
  const refreshSandboxes = useCallback(async () => {
    await qc.cancelQueries({ queryKey: [...qk.sandboxes, filters], exact: true });
    await refetch();
  }, [filters, qc, refetch]);

  const solved = progress.data?.solved ?? 0;
  const points = progress.data?.points ?? 0;
  const streak = progress.data?.streak_days ?? 0;
  const rank = scoreboard.data?.entries.find((entry) => entry.user_id === user?.id)?.rank;
  const stats = [
    { label: "Challenges solved", value: solved, icon: Target },
    { label: "Points", value: points, icon: Trophy },
    { label: "Streak", value: `${streak} ${streak === 1 ? "day" : "days"}`, icon: Flame },
    { label: "Global rank", value: rank ? `#${rank}` : "—", icon: TrendingUp },
  ];
  const topics = groupLearningChallenges(path.data).map(({ key, title, challenges }) => ({
    key,
    title,
    total: challenges.length,
    solved: challenges.filter((challenge) => challenge.solved).length,
  }));

  return (
    <div className="mx-auto w-full max-w-6xl space-y-8">
      <section className="academy-hero">
        <div className="relative z-10 flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-center gap-4">
            <div
              aria-hidden="true"
              className="grid size-16 flex-none place-items-center rounded-full border border-accent/40 bg-accent/10 text-2xl font-bold text-accent"
            >
              {initials(user?.full_name || user?.username || "")}
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-bold tracking-tight">{user?.full_name || user?.username}</h1>
                <span className="badge badge-info">{tierFor(points)}</span>
                <span className="badge">{isStudent ? "Student" : user?.role === "admin" ? "Admin" : "Instructor"}</span>
              </div>
              <p className="text-sm text-muted">@{user?.username}</p>
              <p className="mt-1 text-xs text-subtle">Level {Math.max(1, Math.floor(points / 50) + 1)} · {points} XP earned</p>
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {stats.map(({ label, value, icon: Icon }) => (
              <div key={label} className="rounded-panel border border-line bg-surface/80 px-4 py-3">
                <dt className="flex items-center gap-1.5 text-xs text-muted">
                  <Icon size={13} aria-hidden="true" /> {label}
                </dt>
                <dd className="mt-1 text-xl font-semibold tabular">{value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      {isStudent && (
        <div className="flex flex-wrap gap-2">
          <Link className="btn-primary" to="/trainings"><BookOpen size={15} /> Continue learning</Link>
          <Link className="btn-ghost" to="/challenges">Browse challenges</Link>
          <button type="button" className="btn-ghost ml-auto" disabled={scenarios.isFetching}
            onClick={() => { void scenarios.refetch(); void assignments.refetch(); void progress.refetch(); void path.refetch(); }}>
            <RefreshCw size={14} aria-hidden="true" /> Refresh
          </button>
        </div>
      )}
      {!isStudent && user && (
        <div className="flex flex-wrap gap-2">
          <Link className="btn-primary" to="/instructor/trainings">Open training studio</Link>
          <Link className="btn-ghost" to="/instructor/scenarios">Manage scenarios</Link>
          <Link className="btn-ghost" to="/instructor/sandboxes">All sandboxes</Link>
        </div>
      )}

      <ApiErrorBox error={progress.error ?? path.error ?? scoreboard.error} />
      <LabCategories base={isStudent ? "/" : "/instructor/scenarios"} active={isStudent ? category ?? "all" : undefined} />

      {!!topics.length && (
        <section className="space-y-3" aria-labelledby="learning-path">
          <div className="flex items-center justify-between gap-2">
            <h2 id="learning-path" className="panel-title">
              <BookOpen size={16} aria-hidden="true" /> {isStudent ? "Continue where you left off" : "Learning path"}
            </h2>
            {isStudent && <Link className="text-sm text-accent" to="/learning-path">View path</Link>}
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {topics.slice(0, 6).map((topic) => (
              <Link key={topic.key} className="academy-card" to={`/learning-path?${new URLSearchParams({ topic: topic.key })}`}>
                <div className="flex items-start justify-between gap-3">
                  <h3 className="font-semibold">{topic.title}</h3>
                  <span className="text-xs tabular text-muted">{isStudent ? `${topic.solved}/${topic.total}` : `${topic.total} challenges`}</span>
                </div>
                {isStudent && <progress className="academy-progress" aria-label={`${topic.title} progress`}
                  value={topic.solved} max={topic.total} />}
              </Link>
            ))}
          </div>
        </section>
      )}

      <section className="space-y-3" aria-labelledby="my-sandboxes">
        <h2 id="my-sandboxes" className="panel-title">
          <Server size={16} aria-hidden="true" /> My sandboxes
        </h2>
        <ApiErrorBox error={sandboxes.error} />
        {sandboxes.isPending && <SkeletonRows rows={2} className="h-14" />}
        {liveSandboxes?.length === 0 && (
          <div className="card">
            <EmptyState icon={Server} title="No sandboxes yet">
              Start a lab below and your isolated network will appear here.
            </EmptyState>
          </div>
        )}
        {!!liveSandboxes?.length && (
          <div className="card card-flush divide-y divide-line">
            {liveSandboxes.map((sandbox) => <SandboxRow key={sandbox.id} sandbox={sandbox} onReady={refreshSandboxes} />)}
          </div>
        )}
      </section>

      <section className="space-y-3" aria-labelledby="labs">
        <h2 id="labs" className="panel-title">
          <BookOpen size={16} aria-hidden="true" /> {isStudent && category ? LAB_CATEGORIES[category].label : isStudent ? "Assigned labs" : "Labs"}
        </h2>
        <ApiErrorBox error={scenarios.error ?? assignments.error ?? create.error} />
        {scenarios.isPending && <SkeletonRows rows={2} className="h-32" />}
        {scenarios.data?.items.length === 0 && (
          <div className="card">
            <EmptyState icon={BookOpen} title={isStudent && category ? "No assigned labs in this category" : "No labs available"}>
              {isStudent ? "Labs appear here when your instructor publishes them and assigns them to you." : "Import a scenario to begin building a training."}
            </EmptyState>
          </div>
        )}
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {scenarios.data?.items.map((sc) => {
            const completion = labProgress.get(sc.id);
            const workspaceMode = sc.lab_category && sc.lab_category !== "general" ? `?mode=${sc.lab_category}` : "";
            const due = assignments.data?.find((assignment) => assignment.scenario_id === sc.id)?.due_at;
            const active = sandboxes.data?.items.find((sandbox) =>
              sandbox.scenario_id === sc.id && !["error", "destroyed"].includes(sandbox.status));
            const overdue = !!due && new Date(due) < new Date();
            const diffKey = sc.difficulty.toLowerCase();
            const diffBadge =
              diffKey === "easy" || diffKey === "beginner"
                ? "badge-ok"
                : diffKey === "medium" || diffKey === "intermediate"
                  ? "badge-warn"
                  : diffKey === "hard" || diffKey === "advanced"
                    ? "badge-bad"
                    : "badge-info";
            return (
            <article key={sc.id} className="card flex flex-col gap-3 transition-colors hover:border-line-strong">
              <div className="min-w-0 flex-1 space-y-1.5">
                <h3 className="font-semibold leading-snug">{sc.title}</h3>
                <div className="flex items-center gap-2 text-xs text-muted">
                  <span className={`badge ${diffBadge} capitalize`}>{sc.difficulty}</span>
                  {active && <StatusBadge status={active.status} />}
                </div>
                {completion && completion.total > 0 && (
                  <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
                    <span>{completion.solved}/{completion.total} solved</span>
                    {completion.solved === completion.total && <span className="badge badge-ok">Completed</span>}
                  </div>
                )}
                {due && <p className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  <Calendar size={13} aria-hidden="true" />
                  <span>Due: {new Date(due).toLocaleString("en-US")}</span>
                  {overdue && <span className="badge badge-warn">Overdue</span>}
                </p>}
              </div>
              <div className="mt-auto pt-1">
                {active ? (
                  <Link className="btn-primary" to={`/labs/${active.id}${workspaceMode}`}>
                    <SquareArrowOutUpRight size={14} aria-hidden="true" /> Open lab
                  </Link>
                ) : (
                  <button className="btn-primary" disabled={create.isPending}
                    onClick={() => create.mutate(sc.id, {
                      onSuccess: (sandbox) => { void navigate(`/labs/${sandbox.id}${workspaceMode}`); },
                    })}>
                    <Play size={14} aria-hidden="true" /> Start lab
                  </button>
                )}
              </div>
            </article>
            );
          })}
        </div>
        {isStudent && (
          <TablePagination data={scenarios.data} offset={offset} onChange={setOffset} pending={scenarios.isPending} label="Assigned lab pages" />
        )}
      </section>
    </div>
  );
}

function SandboxRow({ sandbox, onReady }: { sandbox: Sandbox; onReady: () => Promise<void> }) {
  const action = useSandboxAction(sandbox.id);
  const { state, handleEvent, reconcileStatus } = useSandboxSync(sandbox.id);
  useEffect(() => reconcileStatus(sandbox), [reconcileStatus, sandbox]);
  const onEvent = useCallback((event: SandboxEvent) => {
    if (event.type === "sandbox.status" || event.type === "sandbox.destroyed") {
      handleEvent(event);
      void onReady();
    } else if (event.type === "provision.step") {
      handleEvent(event);
    }
  }, [handleEvent, onReady]);
  useSandboxEvents(sandbox.status === "destroyed" ? "" : sandbox.id, onEvent, { onReady });
  const status = state.status ?? sandbox.status;
  const canClose = ["pending", "running", "stopped", "error"].includes(status);
  return (
    <div className="space-y-2 px-4 py-3">
      <div className="flex items-center justify-between gap-3">
        <Link className="link font-mono text-sm" to={`/labs/${sandbox.id}`}>
          {sandbox.id.slice(0, 8)}
        </Link>
        <div className="ml-auto flex items-center gap-3">
          <StatusBadge status={status} />
          {canClose && (
            <button className="btn-danger-quiet btn-sm" disabled={action.isPending || action.tracking}
              onClick={() => {
                if (window.confirm("Close the sandbox and discard its current state?")) action.mutate("destroy");
              }}>Close lab</button>
          )}
        </div>
      </div>
      {sandbox.error_message && <p className="text-sm text-bad">{sandbox.error_message}</p>}
      {state.provision.phase === "running" && <ProvisionBanner provision={state.provision} destroyed={false} />}
      <ApiErrorBox error={action.error} />
      <LabOperationStatus operation={action.operation} tracking={action.tracking} error={action.trackingError} />
    </div>
  );
}
