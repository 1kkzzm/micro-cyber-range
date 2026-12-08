import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { useCreateSandbox, useLearningLabEntry, useSandboxAction } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import Loading from "../components/ui/Loading";
import PageHeader from "../components/ui/PageHeader";
import { sandboxChallengeLink } from "../lib/learningLinks";

export default function LearningLabPage() {
  const { scenarioId = "" } = useParams();
  const [search] = useSearchParams();
  const navigate = useNavigate();
  const entry = useLearningLabEntry(scenarioId);
  const create = useCreateSandbox();
  const { scenario, sandbox_id: sandboxId, action } = entry.data ?? {};
  const target = scenario?.challenges.find((challenge) => challenge.key === search.get("challenge"));
  const context = new URLSearchParams();
  for (const key of ["mode", "training"]) {
    const value = search.get(key);
    if (value) context.set(key, value);
  }
  const training = context.get("training");
  if (!entry.isFetchedAfterMount || entry.isPending || (entry.isFetching && action === "resume")) {
    return <Loading label={entry.isPaused ? "Waiting for a connection…" : "Checking the current lab…"} />;
  }
  if (!entry.error && action === "resume" && sandboxId) {
    return <Navigate to={sandboxChallengeLink(sandboxId, target?.key, context)} replace />;
  }

  return (
    <div className="mx-auto w-full max-w-3xl space-y-4">
      <PageHeader title={scenario?.title ?? "Lab"} description={scenario?.description} />
      <ApiErrorBox error={entry.error ?? create.error} />
      {target && <p className="card">Challenge <strong>{target.title}</strong></p>}
      {!entry.error && action === "cleanup" && sandboxId && <PreviousLab key={sandboxId} sandboxId={sandboxId} />}
      {!entry.error && action === "waiting" && (
        <p role="status" className="notice notice-info">Waiting for the previous lab to finish its current operation…</p>
      )}
      <div className="flex flex-wrap gap-2">
        {!entry.error && action === "start" && (
          <button className="btn-primary" disabled={create.isPending || entry.isFetching} onClick={() => create.mutate(scenarioId, {
            onSuccess: (sandbox) => { void navigate(sandboxChallengeLink(sandbox.id, target?.key, context), { replace: true }); },
            onError: () => { void entry.refetch(); },
          })}>{create.isPending ? "Starting…" : "Start lab"}</button>
        )}
        <Link className="btn-ghost" to={training ? `/trainings/${encodeURIComponent(training)}` : "/"}>{training ? "Back to training" : "Dashboard"}</Link>
      </div>
    </div>
  );
}

function PreviousLab({ sandboxId }: { sandboxId: string }) {
  const cleanup = useSandboxAction(sandboxId);
  return (
    <section className="card space-y-3" aria-label="Previous lab">
      <p className="text-muted">Close the previous lab to free its sandbox slot.</p>
      <ApiErrorBox error={cleanup.error} />
      <button className="btn-ghost" disabled={cleanup.isPending || cleanup.tracking} onClick={() => {
        if (window.confirm("Close the previous lab and discard its current state?")) cleanup.mutate("destroy");
      }}>
        Close previous lab
      </button>
      <LabOperationStatus operation={cleanup.operation} tracking={cleanup.tracking} error={cleanup.trackingError} />
    </section>
  );
}
