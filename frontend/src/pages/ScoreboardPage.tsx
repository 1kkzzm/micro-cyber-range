import { useScoreboard } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import Leaderboard from "../components/scoreboard/Leaderboard";

import { useEventStream } from "../lib/ws";
export default function ScoreboardPage() {
  const lb = useScoreboard();
  const refresh = () => { void lb.refetch(); };
  useEventStream<{ type: string }>("/ws/scoreboard", event => {
    if (event.type === "score.updated") refresh();
  }, { onReady: refresh });
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Scoreboard</h1>
      <div className="card">
        <ApiErrorBox error={lb.error} />
        {lb.data && <Leaderboard data={lb.data} />}
      </div>
    </div>
  );
}
