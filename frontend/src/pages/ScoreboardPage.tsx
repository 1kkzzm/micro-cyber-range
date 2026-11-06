import { useScoreboard } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import Leaderboard from "../components/scoreboard/Leaderboard";

/** TODO(SEC) [Step 8]: subscribe WS /ws/scoreboard -> invalidate query khi có score.updated. */
export default function ScoreboardPage() {
  const lb = useScoreboard();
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
