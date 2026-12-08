import { useState } from "react";
import { useScenarios, useScoreboard } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import Leaderboard from "../components/scoreboard/Leaderboard";
import PageHeader from "../components/ui/PageHeader";
import { SkeletonRows } from "../components/ui/EmptyState";
import { useEventStream } from "../lib/ws";

export default function ScoreboardPage() {
  const [scenarioId, setScenarioId] = useState("");
  const scenarios = useScenarios();
  const lb = useScoreboard(scenarioId || undefined);
  const refresh = () => { void lb.refetch(); };
  useEventStream<{ type: string }>("/ws/scoreboard", event => {
    if (event.type === "score.updated") refresh();
  }, { onReady: refresh });

  return (
    <div className="mx-auto w-full max-w-4xl space-y-4">
      <PageHeader
        title="Scoreboard"
        description="Live ranking of students by points. Updates as flags are scored."
        actions={
          <label className="flex items-center gap-2 text-sm">
            <span className="text-muted">Scenario</span>
            <select
              className="input w-56"
              aria-label="Filter scoreboard by scenario"
              value={scenarioId}
              onChange={(event) => setScenarioId(event.target.value)}
            >
              <option value="">All scenarios</option>
              {scenarios.data?.items.map((sc) => (
                <option key={sc.id} value={sc.id}>
                  {sc.title}
                </option>
              ))}
            </select>
          </label>
        }
      />
      <ApiErrorBox error={lb.error} />
      {lb.isPending && <SkeletonRows rows={4} />}
      {lb.data && (
        <div className="space-y-2">
          <div className="card card-flush overflow-x-auto">
            <Leaderboard data={lb.data} />
          </div>
          {lb.data.generated_at && !Number.isNaN(Date.parse(lb.data.generated_at)) && (
            <p className="text-right font-mono text-xs text-subtle">
              Updated{" "}
              <time dateTime={lb.data.generated_at}>
                {new Date(lb.data.generated_at).toLocaleTimeString("en-US")}
              </time>
            </p>
          )}
        </div>
      )}
    </div>
  );
}
