import clsx from "clsx";

type Tone = "ok" | "warn" | "bad" | "info" | "neutral";

const TONE: Record<string, Tone> = {
  running: "ok",
  up: "ok",
  succeeded: "ok",
  published: "ok",
  pending: "warn",
  created: "warn",
  queued: "warn",
  provisioning: "warn",
  stopping: "warn",
  resetting: "warn",
  destroying: "warn",
  draft: "warn",
  error: "bad",
  failed: "bad",
  stopped: "neutral",
  destroyed: "neutral",
  unknown: "neutral",
};

const TONE_CLASS: Record<Tone, string> = {
  ok: "badge-ok",
  warn: "badge-warn",
  bad: "badge-bad",
  info: "badge-info",
  neutral: "",
};

/** Status pill: tone is derived from the status word; the dot is decorative, the word carries the meaning. */
export default function StatusBadge({
  status,
  tone,
  children,
  className,
}: {
  status: string;
  tone?: Tone;
  children?: string;
  className?: string;
}) {
  const resolved = tone ?? TONE[status.toLowerCase()] ?? "neutral";
  return (
    <span className={clsx("badge", TONE_CLASS[resolved], className)}>
      <span className="badge-dot" aria-hidden="true" />
      {children ?? status}
    </span>
  );
}
