import { Link, Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { useCreateSandbox, useLearningLabEntry, useSandboxAction } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import StandalonePractice, { ChallengeFileDownload } from "../components/learning/StandalonePractice";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import Loading from "../components/ui/Loading";
import PageHeader from "../components/ui/PageHeader";
import { sandboxChallengeLink } from "../lib/learningLinks";
import { SCENARIO_MODES } from "../lib/scenarioModes";
import { useAuth } from "../store/auth";

export default function LearningLabPage() {
  const { scenarioId = "" } = useParams();
  const [search] = useSearchParams();
  const role = useAuth((state) => state.user?.role);
  const navigate = useNavigate();
  const entry = useLearningLabEntry(scenarioId);
  const create = useCreateSandbox();
  const { scenario, sandbox_id: sandboxId, action, standalone = {}, mode } = entry.data ?? {};
  const isAdmin = role === "admin";
  const canPractice = role === "student" || (isAdmin && entry.data?.can_practice === true);
  const canUseWorkspace = canPractice && !entry.error;
  const target = scenario?.challenges.find((challenge) => challenge.key === search.get("challenge"));
  const hasWorkspace = Boolean(scenario && mode !== "files" && mode !== "instance" && (
    target ? !Object.hasOwn(standalone, target.key) :
      scenario.challenges.length === 0 || scenario.challenges.some((item) => !Object.hasOwn(standalone, item.key))
  ));
  const context = new URLSearchParams();
  for (const key of ["mode", "training"]) {
    const value = search.get(key);
    if (value) context.set(key, value);
  }
  if (mode === "network" || mode === "defense") context.set("mode", mode);
  if (isAdmin) context.set("practice", "1");
  const training = context.get("training");
  if (!entry.isFetchedAfterMount || entry.isPending || (entry.isFetching && action === "resume")) {
    return <Loading label={entry.isPaused ? "Waiting for a connection…" : "Checking the current lab…"} />;
  }
  if (canUseWorkspace && action === "resume" && sandboxId && hasWorkspace && target) {
    return <Navigate to={sandboxChallengeLink(sandboxId, target?.key, context)} replace />;
  }

  return (
    <div className="mx-auto w-full max-w-3xl space-y-4">
      <PageHeader title={scenario?.title ?? "Scenario"} description={scenario?.description} />
      <ApiErrorBox error={entry.error ?? create.error} />
      {mode && <span className="badge badge-info">{SCENARIO_MODES[mode].label}</span>}
      {isAdmin && scenario && !entry.error && !canPractice && (
        <p className="notice notice-info">This scenario is preview-only in admin practice.</p>
      )}
      {canUseWorkspace && hasWorkspace && action === "cleanup" && sandboxId && <PreviousLab key={sandboxId} sandboxId={sandboxId} />}
      {canUseWorkspace && hasWorkspace && action === "waiting" && (
        <p role="status" className="notice notice-info">Waiting for the previous lab to finish its current operation…</p>
      )}
      <div className="flex flex-wrap gap-2">
        {canUseWorkspace && hasWorkspace && action === "resume" && sandboxId && (
          <Link className="btn-primary" to={sandboxChallengeLink(sandboxId, target?.key, context)}>Open workspace</Link>
        )}
        {canUseWorkspace && hasWorkspace && action === "start" && (
          <button className="btn-primary" disabled={create.isPending || entry.isFetching} onClick={() => create.mutate(isAdmin ? {
            scenario_id: scenarioId, practice: true,
          } : scenarioId, {
            onSuccess: (sandbox) => { void navigate(sandboxChallengeLink(sandbox.id, target?.key, context), { replace: true }); },
            onError: () => { void entry.refetch(); },
          })}>{create.isPending ? "Starting…" : isAdmin ? "Start practice" : "Start lab"}</button>
        )}
        <Link className="btn-ghost" to={training ? `/trainings/${encodeURIComponent(training)}` : "/learning-path"}>
          {training ? "Back to training" : "Back to learning path"}
        </Link>
      </div>
      {scenario && scenario.challenges.length > 0 && (
        <section className="space-y-3" aria-label="Scenario objectives">
          <h2 className="text-lg font-semibold">Objectives</h2>
          {scenario.challenges.map((challenge) => {
            const delivery = Object.hasOwn(standalone, challenge.key) ? standalone[challenge.key] : undefined;
            return (
              <article className="card space-y-3" key={challenge.id} id={`challenge-${challenge.key}`}>
                <h3 className="font-semibold">{challenge.title}</h3>
                <p className="whitespace-pre-wrap text-muted">{challenge.description}</p>
                <span className="badge">{challenge.points} points</span>
                {delivery && canPractice && <StandalonePractice scenarioId={scenarioId} challengeKey={challenge.key}
                  delivery={delivery} solved={delivery.solved} />}
                {delivery?.mode === "file" && delivery.filename && !canPractice && (
                  <ChallengeFileDownload scenarioId={scenarioId} challengeKey={challenge.key} filename={delivery.filename} />
                )}
              </article>
            );
          })}
        </section>
      )}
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
