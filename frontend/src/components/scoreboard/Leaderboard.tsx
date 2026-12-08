import clsx from "clsx";
import { Trophy } from "lucide-react";
import type { Leaderboard as LB } from "../../api/types";
import { useAuth } from "../../store/auth";
import EmptyState from "../ui/EmptyState";

export default function Leaderboard({ data }: { data: LB }) {
  const currentUserId = useAuth((s) => s.user?.id);
  if (data.entries.length === 0) {
    return (
      <EmptyState icon={Trophy} title="No scores yet">
        Scores appear here as soon as a student solves a challenge.
      </EmptyState>
    );
  }
  return (
    <table className="data-table">
      <caption className="sr-only">Leaderboard</caption>
      <thead>
        <tr>
          <th scope="col" className="w-16">Rank</th>
          <th scope="col">Student</th>
          <th scope="col" className="num">Solved</th>
          <th scope="col" className="num">Points</th>
        </tr>
      </thead>
      <tbody>
        {data.entries.map((e) => {
          const isSelf = Boolean(currentUserId && e.user_id === currentUserId);
          return (
            <tr
              key={e.user_id}
              className={clsx(isSelf && "bg-accent/10")}
            >
              <td className="font-mono text-muted">{e.rank}</td>
              <td className="font-medium">
                <span>{e.username}</span>
                {isSelf && (
                  <span className="badge badge-ok ml-2">You</span>
                )}
              </td>
              <td className="num text-muted">{e.solved}</td>
              <td className="num font-semibold text-accent">{e.score}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
