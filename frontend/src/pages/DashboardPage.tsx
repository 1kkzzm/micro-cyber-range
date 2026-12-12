import { BookOpen, Calendar, Check, Play, RefreshCw, Server } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  useCreateSandbox,
  useLearningProgress,
  useLearningUpdates,
  useSandboxAction,
  useSandboxes,
  useScenarios,
} from "../api/hooks";
import type { LearningProgress, Sandbox, SandboxEvent, ScenarioSummary } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import LabSearch from "../components/LabSearch";
import TablePagination from "../components/TablePagination";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import ProvisionBanner from "../components/topology/ProvisionBanner";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import StatusBadge from "../components/ui/StatusBadge";
import TtlBadge from "../components/ui/TtlBadge";
import { useSandboxSync } from "../lib/sandboxSync";
import { useLabSearch } from "../lib/useLabSearch";
import { useSandboxEvents } from "../lib/ws";
import { useAuth } from "../store/auth";

const deadlineFormat = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

function ProgressSummary({ data }: { data: LearningProgress }) {
  return (
    <span className="flex flex-wrap gap-x-5 gap-y-1 tabular" aria-label="Learning progress">
      <span>
        <strong className="text-fg">{data.solved}</strong> solved
      </span>
      <span>
        <strong className="text-fg">{data.points.toLocaleString()}</strong> points
      </span>
      {data.streak_days > 0 && (
        <span>
          <strong className="text-fg">{data.streak_days}</strong> day streak
        </span>
      )}
    </span>
  );
}

export default function DashboardPage() {
  const user = useAuth((s) => s.user);
  const isStudent = user?.role === "student";
  const filter = useLabSearch();
  const scenarios = useScenarios(isStudent, filter.offset, filter.query);
  const sandboxes = useSandboxes(`owner_id=${user?.id}&include_destroyed=false`);
  const progress = useLearningProgress(isStudent);
  useLearningUpdates(isStudent);

  const navigate = useNavigate();
  const create = useCreateSandbox();
  const { refetch } = sandboxes;
  const refreshSandboxes = useCallback(async () => {
    await refetch();
  }, [refetch]);

  const sessions = sandboxes.data?.items ?? [];
  const active = new Map(
    sessions.filter((s) => s.status !== "error").map((s) => [s.scenario_id, s]),
  );
  const results = new Map(progress.data?.labs.map((lab) => [lab.scenario_id, lab]));
  const summary = progress.data;
  const empty = scenarios.data?.total === 0 && !filter.query && !filter.value.trim();
  const refreshing = scenarios.isFetching || sandboxes.isFetching || progress.isFetching;

  function refreshAll() {
    void scenarios.refetch();
    void sandboxes.refetch();
    if (isStudent) void progress.refetch();
  }

  return (
    <div className="mx-auto w-full max-w-5xl space-y-7 md:py-4">
      <PageHeader
        title="My labs"
        description={
          isStudent && summary && (summary.solved > 0 || summary.streak_days > 0) ? (
            <ProgressSummary data={summary} />
          ) : undefined
        }
        actions={
          <>
            {!isStudent && (
              <Link className="btn" to="/instructor/scenarios">
                Manage scenarios
              </Link>
            )}
            <button
              type="button"
              className="btn-ghost min-h-10 sm:min-h-0"
              disabled={refreshing}
              onClick={refreshAll}
            >
              <RefreshCw size={14} aria-hidden="true" /> Refresh labs
            </button>
          </>
        }
      />

      <ApiErrorBox error={sandboxes.error ?? progress.error} />
      {sandboxes.isPending && <SkeletonRows rows={1} className="h-20" />}
      {sessions.length > 0 && (
        <section
          aria-label="Current sessions"
          className="divide-y divide-line rounded-panel border border-line-strong bg-surface"
        >
          {sessions.map((sandbox) => (
            <SandboxRow key={sandbox.id} sandbox={sandbox} onReady={refreshSandboxes} />
          ))}
        </section>
      )}

      <section aria-label={isStudent ? "Assigned labs" : "Lab library"} className="space-y-3">
        {!empty && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-semibold tracking-tight">
              {isStudent ? "Assigned labs" : "Lab library"}
              {scenarios.data && (
                <span className="ml-2 text-sm font-normal tabular text-subtle">
                  {scenarios.data.total}
                </span>
              )}
            </h2>
            <LabSearch filter={filter} />
          </div>
        )}
        <ApiErrorBox error={scenarios.error ?? create.error} />
        {scenarios.isPending && <SkeletonRows rows={3} className="h-16" />}
        {empty && (
          <div className="border-y border-line py-8">
            <EmptyState icon={BookOpen} title={isStudent ? "No labs assigned yet" : "No labs yet"}>
              {isStudent ? (
                <>
                  Give your instructor your username{" "}
                  <strong className="break-all text-fg">{user?.username}</strong> so they can assign
                  your first lab.
                </>
              ) : (
                <Link className="link" to="/instructor/scenarios/new">
                  Create your first scenario
                </Link>
              )}
            </EmptyState>
          </div>
        )}
        {scenarios.data?.total === 0 && filter.query && (
          <EmptyState title="No matching labs">
            Try a different name or{" "}
            <button className="link cursor-pointer" onClick={() => filter.setValue("")}>
              clear search
            </button>
            .
          </EmptyState>
        )}
        {scenarios.data && scenarios.data.total > 0 && (
          <div className="divide-y divide-line border-y border-line">
            {scenarios.data.items.map((lab) => (
              <LabRow
                key={lab.id}
                lab={lab}
                session={active.get(lab.id)}
                progress={results.get(lab.id)}
                staff={!isStudent}
                starting={create.isPending && create.variables === lab.id}
                disabled={!sandboxes.data || sandboxes.isError || create.isPending}
                start={() =>
                  create.mutate(lab.id, {
                    onSuccess: (sandbox) => {
                      void navigate(`/labs/${sandbox.id}`);
                    },
                  })
                }
              />
            ))}
            <TablePagination
              data={scenarios.data}
              offset={filter.offset}
              onChange={filter.setOffset}
              pending={scenarios.isPending}
              label="Lab pages"
            />
          </div>
        )}
      </section>
    </div>
  );
}

function LabRow({
  lab,
  session,
  progress,
  staff,
  starting,
  disabled,
  start,
}: {
  lab: ScenarioSummary;
  session?: Sandbox;
  progress?: LearningProgress["labs"][number];
  staff: boolean;
  starting: boolean;
  disabled: boolean;
  start: () => void;
}) {
  const complete = progress && progress.total > 0 && progress.solved === progress.total;
  const due = lab.due_at ? new Date(lab.due_at) : null;
  const overdue = due && !complete && due < new Date();
  return (
    <article className="lab-row">
      <div className="min-w-0">
        <h3 className="font-semibold text-[0.96rem] [overflow-wrap:anywhere]">{lab.title}</h3>
        <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[0.8125rem] text-muted">
          <span className="capitalize">{lab.difficulty}</span>
          {staff && <span>{lab.is_published ? "Published" : "Draft"}</span>}
          {due && (
            <time
              dateTime={lab.due_at!}
              className={
                overdue
                  ? "inline-flex items-center gap-1 text-warn"
                  : "inline-flex items-center gap-1"
              }
            >
              <Calendar size={13} aria-hidden="true" /> {overdue ? "Overdue" : "Due"}{" "}
              {deadlineFormat.format(due)}
            </time>
          )}
        </div>
      </div>
      {progress && progress.total > 0 && (
        <div className="lab-result text-xs tabular text-muted">
          {complete ? (
            <span className="inline-flex items-center gap-1 text-ok">
              <Check size={15} aria-hidden="true" />
              Completed
            </span>
          ) : (
            <>
              {progress.solved}/{progress.total} solved
              <progress
                aria-label={`${lab.title} progress`}
                value={progress.solved}
                max={progress.total}
              />
            </>
          )}
        </div>
      )}
      <div className="lab-action">
        {session ? (
          <Link className="link font-medium" to={`/labs/${session.id}`}>
            Open lab
          </Link>
        ) : (
          <button className="btn-ghost" disabled={disabled} onClick={start}>
            <Play size={13} aria-hidden="true" /> {starting ? "Starting…" : "Start lab"}
          </button>
        )}
      </div>
    </article>
  );
}

function SandboxRow({ sandbox, onReady }: { sandbox: Sandbox; onReady: () => Promise<void> }) {
  const action = useSandboxAction(sandbox.id);
  const { state, handleEvent, reconcileStatus } = useSandboxSync(sandbox.id);
  const [confirmClose, setConfirmClose] = useState(false);
  useEffect(() => reconcileStatus(sandbox), [reconcileStatus, sandbox]);
  const onEvent = useCallback(
    (event: SandboxEvent) => {
      if (event.type === "sandbox.status" || event.type === "sandbox.destroyed") {
        handleEvent(event);
        void onReady();
      } else if (event.type === "provision.step") {
        handleEvent(event);
      }
    },
    [handleEvent, onReady],
  );
  useSandboxEvents(sandbox.status === "destroyed" ? "" : sandbox.id, onEvent, { onReady });
  const status = state.status ?? sandbox.status;
  const canClose = ["pending", "running", "stopped", "error"].includes(status);
  return (
    <div className="space-y-2 px-5 py-5">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="min-w-0 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={status} className="capitalize" />
            {sandbox.expires_at && <TtlBadge expiresAt={sandbox.expires_at} />}
          </div>
          <h2 className="text-xl font-semibold tracking-tight [overflow-wrap:anywhere]">
            {sandbox.scenario_title || "Lab session"}
          </h2>
          <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
            <Server size={14} aria-hidden="true" />
            <span>
              {sandbox.nodes.length} {sandbox.nodes.length === 1 ? "node" : "nodes"}
            </span>
            <span className="border-l border-line-strong pl-2 font-mono">
              {sandbox.id.slice(0, 8)}
            </span>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Link className="btn-primary min-h-10" to={`/labs/${sandbox.id}`}>
            {status === "running" ? "Continue lab" : "View session"}
          </Link>
          {canClose && (
            <button
              className="cursor-pointer p-2 text-muted hover:text-bad disabled:opacity-50"
              disabled={action.isPending || action.tracking}
              onClick={() => setConfirmClose(true)}
            >
              Close lab
            </button>
          )}
        </div>
      </div>
      {sandbox.error_message && <p className="text-sm text-bad">{sandbox.error_message}</p>}
      {state.provision.phase === "running" && (
        <ProvisionBanner provision={state.provision} destroyed={false} />
      )}
      <ApiErrorBox error={action.error} />
      <LabOperationStatus
        operation={action.operation}
        tracking={action.tracking}
        error={action.trackingError}
      />
      <ConfirmDialog
        open={confirmClose}
        title="Close lab?"
        description={`Closing this session discards unsaved work in ${sandbox.scenario_title || "this lab"}.`}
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
