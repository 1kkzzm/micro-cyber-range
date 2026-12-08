import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, Calendar, Play, RefreshCw, Server, SquareArrowOutUpRight } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { qk, useAssignments, useCreateSandbox, useLearningProgress, useLearningUpdates, useSandboxAction, useSandboxes, useScenarios } from "../api/hooks";
import type { Sandbox, SandboxEvent } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import StatusBadge from "../components/ui/StatusBadge";
import TtlBadge from "../components/ui/TtlBadge";
import ProvisionBanner from "../components/topology/ProvisionBanner";
import { difficultyBadge } from "../lib/badges";
import { useSandboxSync } from "../lib/sandboxSync";
import { useSandboxEvents } from "../lib/ws";
import { useAuth } from "../store/auth";

export default function DashboardPage() {
  const user = useAuth((s) => s.user);
  const isStudent = user?.role === "student";
  const progress = useLearningProgress(isStudent);
  useLearningUpdates(isStudent);
  const labProgress = new Map(progress.data?.labs.map((lab) => [lab.scenario_id, lab]));
  const qc = useQueryClient();
  const filters = user ? `owner_id=${user.id}` : "";
  const scenarios = useScenarios(isStudent);
  const scenarioTitles = new Map(scenarios.data?.items.map((sc) => [sc.id, sc.title]));
  const sandboxes = useSandboxes(filters);
  // Destroyed sandboxes are history only: hide them from the student dashboard.
  const liveSandboxes = sandboxes.data?.items.filter((s) => s.status !== "destroyed");
  const assignments = useAssignments(undefined, isStudent);
  const navigate = useNavigate();
  const create = useCreateSandbox();
  const [launchingId, setLaunchingId] = useState<string | null>(null);
  const { refetch } = sandboxes;
  const refreshSandboxes = useCallback(async () => {
    await qc.cancelQueries({ queryKey: [...qk.sandboxes, filters], exact: true });
    await refetch();
  }, [filters, qc, refetch]);

  return (
    <div className="mx-auto w-full max-w-6xl space-y-8">
      <PageHeader
        title={<>Hello, {user?.full_name || user?.username}</>}
        description={isStudent && user ? `@${user.username} · Student` : "Pick up a running lab or start a new one."}
        actions={isStudent ? (
          <button type="button" className="btn-ghost" disabled={scenarios.isFetching}
            onClick={() => { void scenarios.refetch(); void assignments.refetch(); void progress.refetch(); }}>
            <RefreshCw size={14} aria-hidden="true" /> Refresh labs
          </button>
        ) : (
          <Link className="btn-primary" to="/instructor/scenarios">Manage scenarios</Link>
        )}
      />

      {isStudent && (
        <section className="space-y-3" aria-label="Learning progress">
          <ApiErrorBox error={progress.error} />
          {progress.isPending && <SkeletonRows rows={1} className="h-20" />}
          {progress.data && (
            <dl className="grid gap-3 sm:grid-cols-3">
              {[
                { label: "Challenges solved", value: progress.data.solved, accent: false },
                { label: "Total points", value: progress.data.points, accent: true },
                {
                  label: "Current streak",
                  value: `${progress.data.streak_days} ${progress.data.streak_days === 1 ? "day" : "days"}`,
                  accent: false,
                },
              ].map(({ label, value, accent }) => (
                <div key={label} className="card">
                  <dt className="font-mono text-[11px] uppercase tracking-wider text-subtle">{label}</dt>
                  <dd className={`mt-1 font-mono text-2xl font-bold tabular ${accent ? "text-accent" : "text-fg"}`}>
                    {value}
                  </dd>
                </div>
              ))}
            </dl>
          )}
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
            {liveSandboxes.map((sandbox) => (
              <SandboxRow
                key={sandbox.id}
                sandbox={sandbox}
                scenarioTitle={sandbox.scenario_id ? scenarioTitles.get(sandbox.scenario_id) : undefined}
                onReady={refreshSandboxes}
              />
            ))}
          </div>
        )}
      </section>

      <section className="space-y-3" aria-labelledby="labs">
        <h2 id="labs" className="panel-title">
          <BookOpen size={16} aria-hidden="true" /> {isStudent ? "Assigned labs" : "Labs"}
        </h2>
        <ApiErrorBox error={scenarios.error ?? assignments.error ?? create.error} />
        {scenarios.isPending && <SkeletonRows rows={2} className="h-32" />}
        {scenarios.data?.items.length === 0 && (
          <div className="card">
            <EmptyState icon={BookOpen} title="No labs available">
              Labs appear here when your instructor publishes them and assigns them to you.
            </EmptyState>
          </div>
        )}
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {scenarios.data?.items.map((sc) => {
            const completion = labProgress.get(sc.id);
            const pct = completion && completion.total > 0
              ? Math.round((completion.solved / completion.total) * 100)
              : 0;
            const due = assignments.data?.find((assignment) => assignment.scenario_id === sc.id)?.due_at;
            const active = sandboxes.data?.items.find((sandbox) =>
              sandbox.scenario_id === sc.id && !["error", "destroyed"].includes(sandbox.status));
            const overdue = !!due && new Date(due) < new Date();
            const isLaunching = create.isPending && launchingId === sc.id;
            return (
            <article key={sc.id} className="card flex flex-col gap-3 transition-colors hover:border-line-strong">
              <div className="min-w-0 flex-1 space-y-2">
                <h3 className="font-semibold leading-snug">{sc.title}</h3>
                <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
                  <span className={`badge ${difficultyBadge(sc.difficulty)} capitalize`}>{sc.difficulty}</span>
                  {active && <StatusBadge status={active.status} />}
                </div>
                {completion && completion.total > 0 && (
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                      <span className="font-mono tabular">{completion.solved}/{completion.total} solved</span>
                      {completion.solved === completion.total && <span className="badge badge-ok">Completed</span>}
                    </div>
                    <div className="h-1 w-full overflow-hidden rounded-full bg-raised" aria-hidden="true">
                      <div className="h-full bg-accent" style={{ width: `${pct}%` }} />
                    </div>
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
                  <Link className="btn-primary" to={`/labs/${active.id}`}>
                    <SquareArrowOutUpRight size={14} aria-hidden="true" /> Open lab
                  </Link>
                ) : (
                  <button className="btn-primary" disabled={create.isPending}
                    onClick={() => {
                      setLaunchingId(sc.id);
                      create.mutate(sc.id, {
                        onSuccess: (sandbox) => { void navigate(`/labs/${sandbox.id}`); },
                        onSettled: () => setLaunchingId(null),
                      });
                    }}>
                    <Play size={14} aria-hidden="true" /> {isLaunching ? "Starting…" : "Start lab"}
                  </button>
                )}
              </div>
            </article>
            );
          })}
        </div>
      </section>
    </div>
  );
}

function SandboxRow({
  sandbox,
  scenarioTitle,
  onReady,
}: {
  sandbox: Sandbox;
  scenarioTitle?: string;
  onReady: () => Promise<void>;
}) {
  const action = useSandboxAction(sandbox.id);
  const { state, handleEvent, reconcileStatus } = useSandboxSync(sandbox.id);
  const [confirmClose, setConfirmClose] = useState(false);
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
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <Link className="link font-mono text-sm" to={`/labs/${sandbox.id}`}>
            {sandbox.id.slice(0, 8)}
          </Link>
          {scenarioTitle && <span className="truncate text-sm font-medium text-fg">{scenarioTitle}</span>}
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-2.5">
          {sandbox.expires_at && <TtlBadge expiresAt={sandbox.expires_at} />}
          <StatusBadge status={status} />
          {canClose && (
            <button className="btn-danger-quiet btn-sm" disabled={action.isPending || action.tracking}
              onClick={() => setConfirmClose(true)}>Close lab</button>
          )}
        </div>
      </div>
      {sandbox.error_message && <p className="text-sm text-bad">{sandbox.error_message}</p>}
      {state.provision.phase === "running" && <ProvisionBanner provision={state.provision} destroyed={false} />}
      <ApiErrorBox error={action.error} />
      <LabOperationStatus operation={action.operation} tracking={action.tracking} error={action.trackingError} />
      <ConfirmDialog
        open={confirmClose}
        title="Close lab?"
        description="Close the sandbox and discard its current state?"
        confirmLabel="Close lab"
        tone="danger"
        pending={action.isPending}
        onCancel={() => setConfirmClose(false)}
        onConfirm={() => {
          setConfirmClose(false);
          action.mutate("destroy");
        }}
      />
    </div>
  );
}
