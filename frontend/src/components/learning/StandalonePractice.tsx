import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Download, Flag, Terminal } from "lucide-react";
import { useId, useState } from "react";
import { api, apiBlob } from "../../api/client";
import type { components } from "../../api/schema";
import ApiErrorBox from "../ApiErrorBox";

type Delivery = components["schemas"]["StandaloneChallenge"];
type Instance = components["schemas"]["TcpInstance"];
type Result = components["schemas"]["SubmitResult"];

function challengePath(scenarioId: string, challengeKey: string) {
  return `/learning/labs/${scenarioId}/challenges/${encodeURIComponent(challengeKey)}`;
}

export function ChallengeFileDownload({ scenarioId, challengeKey, filename }: {
  scenarioId: string;
  challengeKey: string;
  filename: string;
}) {
  const download = useMutation({
    mutationFn: async () => {
      const url = URL.createObjectURL(await apiBlob(`${challengePath(scenarioId, challengeKey)}/file`));
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
    },
  });
  return (
    <div className="space-y-2">
      <button className="btn-ghost btn-sm max-w-full whitespace-normal break-all" type="button"
        disabled={download.isPending} onClick={() => download.mutate()}>
        <Download size={15} className="shrink-0" aria-hidden="true" />
        {download.isPending ? "Downloading…" : `Download ${filename}`}
      </button>
      <ApiErrorBox error={download.error} />
    </div>
  );
}

export default function StandalonePractice({ scenarioId, challengeKey, delivery, solved = false }: {
  scenarioId: string;
  challengeKey: string;
  delivery: Delivery;
  solved?: boolean;
}) {
  const queryClient = useQueryClient();
  const flagId = useId();
  const [flag, setFlag] = useState("");
  const path = challengePath(scenarioId, challengeKey);
  const instance = useMutation({
    mutationFn: async () => {
      const connection = await api<Instance>(`${path}/instance`, { method: "POST" });
      return { ...connection, expiresAt: Date.now() + connection.expires_in * 1_000 };
    },
  });
  const submit = useMutation({
    mutationFn: (value: string) => api<Result>(`${path}/submissions`, { method: "POST", body: { flag: value } }),
    onSuccess: async (result) => {
      if (!result.correct) return;
      setFlag("");
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["learning"] }),
        queryClient.invalidateQueries({ queryKey: ["scoreboard"] }),
        queryClient.invalidateQueries({ queryKey: ["challenges"] }),
      ]);
    },
  });
  const result = submit.data;
  const filename = delivery.filename;

  return (
    <div className="space-y-3">
      {delivery.mode === "file" && filename && (
        <ChallengeFileDownload scenarioId={scenarioId} challengeKey={challengeKey} filename={filename} />
      )}
      {delivery.mode === "tcp" && (
        <div className="space-y-2">
          <button className="btn-ghost btn-sm" type="button" disabled={instance.isPending} onClick={() => instance.mutate()}>
            <Terminal size={15} aria-hidden="true" />
            {instance.isPending ? "Starting…" : instance.data ? "Open a new instance" : "Open instance"}
          </button>
          {instance.data && (
            <div className="rounded-control border border-line bg-raised p-3 text-sm">
              <p>Connect from your own terminal, then enter the instance code when prompted.</p>
              <code className="my-2 block select-all break-all">{`nc ${instance.data.host} ${instance.data.port}`}</code>
              <p>Instance code <code className="select-all break-all">{instance.data.code}</code></p>
              <p className="text-muted">Valid until {new Date(instance.data.expiresAt).toLocaleTimeString()}.</p>
            </div>
          )}
        </div>
      )}
      {(delivery.hints?.length ?? 0) > 0 && (
        <details className="text-sm text-muted">
          <summary className="cursor-pointer">Show hints</summary>
          <ul className="mt-2 list-inside list-disc">
            {delivery.hints?.map((hint, index) => <li key={index}>{hint}</li>)}
          </ul>
        </details>
      )}
      {!solved && !result?.correct && (
        <form className="flex flex-wrap items-end gap-2" onSubmit={(event) => {
          event.preventDefault();
          if (flag.trim() && !submit.isPending) submit.mutate(flag.trim());
        }}>
          <label className="field w-full max-w-sm" htmlFor={flagId}>
            <span>Flag</span>
            <input className="input w-full font-mono" id={flagId} value={flag}
              autoComplete="off" spellCheck={false} maxLength={128} onChange={(event) => setFlag(event.target.value)} />
          </label>
          <button className="btn-primary" type="submit" disabled={submit.isPending || !flag.trim()}>
            <Flag size={14} aria-hidden="true" /> {submit.isPending ? "Checking…" : "Submit flag"}
          </button>
        </form>
      )}
      {result && (
        <p role="status" className={result.correct ? "text-sm text-ok" : "text-sm text-bad"}>
          {result.already_solved ? "Already solved." : result.correct ? `Correct flag. +${result.points_awarded} points.` : "Incorrect flag."}
        </p>
      )}
      {!result && solved && <p className="text-sm text-ok">Solved</p>}
      <ApiErrorBox error={instance.error ?? submit.error} />
    </div>
  );
}
