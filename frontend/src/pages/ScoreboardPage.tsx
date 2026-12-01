import { useScoreboard } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import Leaderboard from "../components/scoreboard/Leaderboard";
import PageHeader from "../components/ui/PageHeader";
import { SkeletonRows } from "../components/ui/EmptyState";

import { useEventStream } from "../lib/ws";
export default function ScoreboardPage() {
  const lb = useScoreboard();
  const refresh = () => { void lb.refetch(); };
  useEventStream<{ type: string }>("/ws/scoreboard", event => {
    if (event.type === "score.updated") refresh();
  }, { onReady: refresh });
  return (
    <div className="w-full max-w-4xl space-y-4">
      <PageHeader title="Scoreboard" description="Live ranking of students by points. Updates as flags are scored." />
      <ApiErrorBox error={lb.error} />
      {lb.isPending && <SkeletonRows rows={4} />}
      {lb.data && (
        <div className="card card-flush">
          <Leaderboard data={lb.data} />
        </div>
      )}
    </div>
  );
}
