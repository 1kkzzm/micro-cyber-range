import { Flag } from "lucide-react";
import { useState } from "react";
import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { useCreateSandbox, useLearningLabEntry, useSandboxAction } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import Loading from "../components/ui/Loading";
import PageHeader from "../components/ui/PageHeader";
import { difficultyBadge } from "../lib/badges";
import { sandboxChallengeLink } from "../lib/learningLinks";

export default function LearningLabPage() {
  const { scenarioId = "" } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const entry = useLearningLabEntry(scenarioId);
  const create = useCreateSandbox();
  const { scenario, sandbox_id: sandboxId, action } = entry.data ?? {};
  const target = scenario?.challenges.find((challenge) => challenge.key === search.get("challenge"));
  if (!entry.isFetchedAfterMount || entry.isPending || (entry.isFetching && action === "resume")) {
    return <Loading label={entry.isPaused ? "Waiting for a connection…" : "Checking the current lab…"} />;
  }
  if (!entry.error && action === "resume" && sandboxId) {
    return <Navigate to={sandboxChallengeLink(sandboxId, target?.key)} replace />;
  }

  return (
    <div className="mx-auto w-full max-w-3xl space-y-4">
      <PageHeader title={scenario?.title ?? "Lab"} description={scenario?.description} />
      <ApiErrorBox error={entry.error ?? create.error} />
      {target && (
        <section className="card space-y-2" aria-label="Target challenge">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="panel-title">
              <Flag size={16} aria-hidden="true" />
              <span>Challenge <strong>{target.title}</strong></span>
            </h2>
            <div className="flex items-center gap-2">
              {scenario?.difficulty && (
                <span className={`badge ${difficultyBadge(scenario.difficulty)} capitalize`}>
                  {scenario.difficulty}
                </span>
              )}
              {target.type && <span className="badge font-mono uppercase">{target.type}</span>}
              {target.points != null && (
                <span className="badge badge-info tabular">{target.points} pts</span>
              )}
            </div>
          </div>
          {target.description && <p className="text-sm text-muted">{target.description}</p>}
        </section>
      )}
      {!entry.error && action === "cleanup" && sandboxId && <PreviousLab key={sandboxId} sandboxId={sandboxId} />}
      {!entry.error && action === "waiting" && (
        <p role="status" className="notice notice-info">Waiting for the previous lab to finish its current operation…</p>
      )}
      <div className="flex flex-wrap gap-2">
        {!entry.error && action === "start" && (
          <button className="btn-primary" disabled={create.isPending || entry.isFetching} onClick={() => create.mutate(scenarioId, {
            onSuccess: (sandbox) => { void navigate(sandboxChallengeLink(sandbox.id, target?.key), { replace: true }); },
            onError: () => { void entry.refetch(); },
          })}>{create.isPending ? "Starting…" : "Start lab"}</button>
        )}
        <Link className="btn-ghost" to="/">Dashboard</Link>
      </div>
    </div>
  );
}

function PreviousLab({ sandboxId }: { sandboxId: string }) {
  const cleanup = useSandboxAction(sandboxId);
  const [confirming, setConfirming] = useState(false);
  return (
    <section className="card space-y-3" aria-label="Previous lab">
      <p className="text-muted">Close the previous lab to free its sandbox slot.</p>
      <ApiErrorBox error={cleanup.error} />
      <button
        className="btn-danger-quiet"
        disabled={cleanup.isPending || cleanup.tracking}
        onClick={() => setConfirming(true)}
      >
        Close previous lab
      </button>
      <LabOperationStatus operation={cleanup.operation} tracking={cleanup.tracking} error={cleanup.trackingError} />
      <ConfirmDialog
        open={confirming}
        title="Close previous lab?"
        description="Close the previous lab and discard its current state?"
        confirmLabel="Close previous lab"
        tone="danger"
        pending={cleanup.isPending}
        onCancel={() => setConfirming(false)}
        onConfirm={() => {
          setConfirming(false);
          cleanup.mutate("destroy");
        }}
      />
    </section>
  );
}
