import { CheckCircle2, Loader2, ShieldCheck, XCircle } from "lucide-react";
import { useEffect } from "react";
import { useDefenseStatus } from "../api/hooks";
import type { DefenseRound, SandboxEvent } from "../api/types";

function RoundMark({ passed }: { passed: boolean | null }) {
  if (passed === null) return <Loader2 size={13} className="animate-spin" aria-hidden="true" />;
  return passed ? (
    <CheckCircle2 size={13} className="text-ok" aria-hidden="true" />
  ) : (
    <XCircle size={13} className="text-bad" aria-hidden="true" />
  );
}

function roundTone(round: DefenseRound) {
  if (round.status === "running") return "badge-warn";
  if (round.status === "failed") return "badge-bad";
  return round.sla_passed && round.defense_passed ? "badge-ok" : "badge-info";
}

export default function DefensePanel({
  sandboxId,
  events,
}: {
  sandboxId: string;
  events: SandboxEvent[];
}) {
  const status = useDefenseStatus(sandboxId);
  const { refetch } = status;
  const defenseEvents = events.filter((event) => event.type.startsWith("defense.")).length;
  useEffect(() => {
    if (defenseEvents > 0) void refetch();
  }, [defenseEvents, refetch]);
  const data = status.data;
  if (!data?.enabled) return null;
  const finished = data.history.filter((round) => round.status === "finished").length;
  const running = data.history.find((round) => round.status === "running");
  return (
    <section className="card space-y-3" aria-labelledby="defense-rounds">
      <div className="flex items-center justify-between gap-2">
        <h3 id="defense-rounds" className="panel-title text-accent">
          <ShieldCheck size={16} aria-hidden="true" /> Blue Team rounds
        </h3>
        <span className="badge badge-info">{finished}/{data.rounds}</span>
      </div>
      <p className="text-xs text-muted">
        Attacks run automatically at the start of each round. Keep the valid service reachable
        (<span className="text-ok">SLA {data.points_sla} pts</span>) while blocking the restricted
        source (<span className="text-accent">Defense {data.points_defense} pts</span>).
      </p>
      {running ? (
        <p role="status" className="notice notice-warn flex items-center gap-2 py-2 text-sm">
          <Loader2 size={14} className="animate-spin" aria-hidden="true" />
          Round {running.round_no} is running — checks fire after {data.round_seconds}s.
        </p>
      ) : finished === 0 ? (
        <p className="text-sm text-muted">Waiting for the first round…</p>
      ) : null}
      {data.history.length > 0 && (
        <ul className="divide-y divide-line">
          {data.history.map((round) => (
            <li key={round.round_no} className="flex flex-wrap items-center gap-2 py-2 text-sm first:pt-0 last:pb-0">
              <span className="font-mono text-xs text-muted">R{round.round_no}</span>
              <span className={`badge ${roundTone(round)}`}>{round.status}</span>
              <span className="inline-flex items-center gap-1 text-xs text-muted">
                <RoundMark passed={round.sla_passed} /> SLA
              </span>
              <span className="inline-flex items-center gap-1 text-xs text-muted">
                <RoundMark passed={round.defense_passed} /> Defense
              </span>
              <span className="ml-auto tabular font-medium">{round.points} pts</span>
              {round.detail && <span className="w-full text-xs text-subtle">{round.detail}</span>}
            </li>
          ))}
        </ul>
      )}
      <p className="flex items-center justify-between border-t border-line pt-2 text-sm">
        <span className="text-muted">Defense points</span>
        <span className="tabular text-lg font-semibold">{data.total_points}</span>
      </p>
    </section>
  );
}
