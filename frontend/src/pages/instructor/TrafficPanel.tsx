import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Play, Square } from "lucide-react";
import { api } from "../../api/client";
import type { AttackRun, TrafficProfile } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import StatusBadge from "../../components/ui/StatusBadge";

const pending = (run: AttackRun) => run.status === "queued" || run.status === "running";

export default function TrafficPanel({ sandboxId, available }: { sandboxId: string; available: boolean }) {
  const qc = useQueryClient();
  const base = `/sandboxes/${sandboxId}`;
  const historyKey = ["traffic-runs", sandboxId];
  const profiles = useQuery({
    queryKey: ["traffic-profiles", sandboxId],
    queryFn: () => api<TrafficProfile[]>(`${base}/traffic`),
  });
  const history = useQuery({
    queryKey: historyKey,
    queryFn: async () => (await api<AttackRun[]>(`${base}/attack-runs`)).filter((run) => run.kind === "traffic"),
    enabled: Boolean(profiles.data?.length),
    refetchInterval: ({ state }) => state.data?.some(pending) ? 1000 : false,
  });
  const control = useMutation({
    mutationFn: ({ name, action }: { name: string; action: "start" | "stop" }) =>
      api<AttackRun>(`${base}/traffic/${encodeURIComponent(name)}/${action}`, { method: "POST" }),
    onSuccess: (run) => {
      qc.setQueryData<AttackRun[]>(historyKey, (previous = []) => [run, ...previous]);
      void qc.invalidateQueries({ queryKey: historyKey });
    },
  });

  if (profiles.data?.length === 0) return null;
  return (
    <section className="card space-y-3" aria-label="Background traffic">
      <h3 className="panel-title"><Activity size={16} aria-hidden="true" /> Background traffic</h3>
      <ApiErrorBox error={profiles.error ?? history.error ?? control.error} />
      <ul className="divide-y divide-line">
        {profiles.data?.map((profile) => {
          const latest = history.data?.find((run) => run.attack_key === profile.name);
          const busy = !available || control.isPending || Boolean(latest && pending(latest));
          return (
            <li key={profile.name} className="space-y-2 py-2 text-sm first:pt-0 last:pb-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <strong className="font-medium">{profile.name}</strong>
                {latest && <StatusBadge status={latest.status} />}
              </div>
              <p className="text-xs text-muted">{profile.profile.toUpperCase()} · {profile.from} → {profile.target} · {profile.rate}</p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className="btn-primary btn-sm" disabled={busy} aria-label={`Start ${profile.name}`}
                  onClick={() => control.mutate({ name: profile.name, action: "start" })}>
                  <Play size={13} aria-hidden="true" /> Start
                </button>
                <button type="button" className="btn-ghost btn-sm" disabled={busy} aria-label={`Stop ${profile.name}`}
                  onClick={() => control.mutate({ name: profile.name, action: "stop" })}>
                  <Square size={13} aria-hidden="true" /> Stop
                </button>
              </div>
              {latest?.output && <p role="status" className="break-words text-xs text-muted">{latest.output}</p>}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
