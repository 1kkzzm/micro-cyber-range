import type { Leaderboard as LB } from "../../api/types";

export default function Leaderboard({ data }: { data: LB }) {
  if (data.entries.length === 0) return <p className="text-slate-400">Chưa có điểm.</p>;
  return (
    <table aria-label="Bảng xếp hạng" className="w-full text-sm">
      <thead className="text-left text-slate-400">
        <tr>
          <th scope="col" className="py-2">Hạng</th>
          <th scope="col">Sinh viên</th>
          <th scope="col" className="text-right">Đã giải</th>
          <th scope="col" className="text-right">Điểm</th>
        </tr>
      </thead>
      <tbody>
        {data.entries.map((e) => (
          <tr key={e.user_id} className="border-t border-slate-800">
            <td className="py-2 font-mono">{e.rank}</td>
            <td className="break-all px-1">{e.username}</td>
            <td className="text-right">{e.solved}</td>
            <td className="text-right font-semibold text-cyan-300">{e.score}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
