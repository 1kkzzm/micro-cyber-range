import { useState } from "react";
import { useScoreboard } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import Leaderboard from "../components/scoreboard/Leaderboard";

import { useEventStream } from "../lib/ws";
export default function ScoreboardPage() {
  const lb = useScoreboard();
  const [offline, setOffline] = useState(false);
  const refresh = () => { void lb.refetch(); };
  useEventStream<{ type: string }>("/ws/scoreboard", event => {
    if (event.type === "score.updated") refresh();
  }, {
    onReady: () => {
      setOffline(false);
      refresh();
    },
    onStateChange: ({ kind }) => {
      if (kind !== "open" && kind !== "connecting") setOffline(true);
    },
  });
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Bảng xếp hạng</h1>
      <div className="card">
        {lb.isPending && <p role="status">Đang tải bảng điểm…</p>}
        {offline && <p role="status" className="text-amber-300">Cập nhật trực tiếp đang gián đoạn.</p>}
        <ApiErrorBox error={lb.error} />
        {(lb.isError || offline) && (
          <button className="btn-ghost my-2" disabled={lb.isFetching} onClick={refresh}>
            Làm mới bảng điểm
          </button>
        )}
        {lb.data && <Leaderboard data={lb.data} />}
      </div>
    </div>
  );
}
