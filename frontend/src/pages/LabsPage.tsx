import { useQueryClient } from "@tanstack/react-query";
import { BookOpen, Calendar, Play, Server, SquareArrowOutUpRight } from "lucide-react";
import { useCallback, useEffect } from "react";
import { Link, useNavigate } from "react-router";
import {
  qk, useAssignments, useCreateSandbox, useLearningProgress, useLearningUpdates,
  useSandboxAction, useSandboxes, useScenarios,
} from "../api/hooks";
import type { Sandbox, SandboxEvent } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import LabCategories from "../components/layout/LabCategories";
import TablePagination from "../components/TablePagination";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import StatusBadge from "../components/ui/StatusBadge";
import ProvisionBanner from "../components/topology/ProvisionBanner";
import { LAB_CATEGORIES, useLabCategoryFilter } from "../lib/labCategories";
import { learningLabLink } from "../lib/learningLinks";
import { useSandboxSync } from "../lib/sandboxSync";
import { useSandboxEvents } from "../lib/ws";
import { useAuth } from "../store/auth";

export default function LabsPage() {
  const user = useAuth((state) => state.user);
  const isStudent = user?.role === "student";
  const { category, offset, setOffset } = useLabCategoryFilter();
  const progress = useLearningProgress(Boolean(user));
  useLearningUpdates(Boolean(user));
  const labProgress = new Map(progress.data?.labs.map((lab) => [lab.scenario_id, lab]));
  const qc = useQueryClient();
  const filters = user ? `owner_id=${user.id}` : "";
  const scenarios = useScenarios(isStudent, offset, category);
  const sandboxes = useSandboxes(filters);
  const liveSandboxes = sandboxes.data?.items.filter((s) => s.status !== "destroyed");
  const assignments = useAssignments(undefined, isStudent);
  const navigate = useNavigate();
  const create = useCreateSandbox();
  const { refetch } = sandboxes;
  const refreshSandboxes = useCallback(async () => {
    await qc.cancelQueries({ queryKey: [...qk.sandboxes, filters], exact: true });
    await refetch();
  }, [filters, qc, refetch]);

  return (
    <div className="academy-page">
      <PageHeader title="Labs" description={isStudent ? "Start an assigned lab or return to your sandbox." : "Find a lab to try, or manage your own sandboxes."} />
      <LabCategories base="/labs" active={category ?? "all"} />
      <section className="space-y-3" aria-labelledby="my-sandboxes">
        <h2 id="my-sandboxes" className="panel-title">
          <Server size={16} aria-hidden="true" /> My sandboxes
        </h2>
        <ApiErrorBox error={sandboxes.error} />
        {sandboxes.isPending && <SkeletonRows rows={2} className="h-14" />}
        {liveSandboxes?.length === 0 && (
          <div className="card">
            <EmptyState icon={Server} title="No sandboxes yet">
              Start a lab with a workspace to see its sandbox here.
            </EmptyState>
          </div>
        )}
        {!!liveSandboxes?.length && (
          <div className="card card-flush divide-y divide-line">
            {liveSandboxes.map((sandbox) => <SandboxRow key={sandbox.id} sandbox={sandbox} onReady={refreshSandboxes} />)}
          </div>
        )}
      </section>

      <section className="space-y-3" aria-labelledby="available-labs">
        <h2 id="available-labs" className="panel-title">
          <BookOpen size={16} aria-hidden="true" /> {category ? LAB_CATEGORIES[category].label : isStudent ? "Assigned labs" : "Labs"}
        </h2>
        <ApiErrorBox error={scenarios.error ?? assignments.error ?? create.error} />
        {scenarios.isPending && <SkeletonRows rows={2} className="h-32" />}
        {scenarios.data?.items.length === 0 && (
          <div className="card">
            <EmptyState icon={BookOpen} title={category ? "No labs in this category" : "No labs available"}>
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
                {sc.is_published && (isStudent || user?.role === "admin" || sc.lab_category === "ctf") ? (
                  <Link className="btn-primary" to={learningLabLink(sc.id)}>Open scenario</Link>
                ) : active ? (
                  <Link className="btn-primary" to={`/labs/${active.id}${workspaceMode}`}>
                    <SquareArrowOutUpRight size={14} aria-hidden="true" /> Open lab
                  </Link>
                ) : !sc.is_published ? (
                  <Link className="btn-ghost" to={`/instructor/scenarios/${sc.id}`}>View draft</Link>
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
        <TablePagination data={scenarios.data} offset={offset} onChange={setOffset} pending={scenarios.isPending} label="Lab pages" />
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
