import type { Leaderboard as LB } from "../../api/types";

export default function Leaderboard({ data }: { data: LB }) {
  if (data.entries.length === 0) return <p className="text-slate-500">No scores yet.</p>;
  return (
    <table className="w-full text-sm">
      <thead className="text-left text-slate-400">
        <tr>
          <th className="py-2">#</th>
          <th>Student</th>
          <th className="text-right">Solved</th>
          <th className="text-right">Points</th>
        </tr>
      </thead>
      <tbody>
        {data.entries.map((e) => (
          <tr key={e.user_id} className="border-t border-slate-800">
            <td className="py-2 font-mono">{e.rank}</td>
            <td>{e.username}</td>
            <td className="text-right">{e.solved}</td>
            <td className="text-right font-semibold text-cyan-300">{e.score}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
