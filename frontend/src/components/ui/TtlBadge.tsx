import clsx from "clsx";
import { Clock } from "lucide-react";
import { useEffect, useState } from "react";
import { remainingTtlSeconds } from "../../lib/ttl";

/** Displays remaining sandbox TTL without using role="status" so ProvisionBanner status stays unique. */
export default function TtlBadge({
  expiresAt,
  className,
}: {
  expiresAt?: string | null;
  className?: string;
}) {
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    if (!expiresAt || Number.isNaN(Date.parse(expiresAt))) return;
    const id = window.setInterval(() => setNow(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, [expiresAt]);

  const secs = remainingTtlSeconds(expiresAt, now);
  if (secs === null) return null;

  let label: string;
  let tone = "";
  if (secs <= 0) {
    label = "Expired";
    tone = "badge-bad";
  } else if (secs < 60) {
    label = "<1m left";
    tone = "badge-bad";
  } else {
    const mins = Math.floor(secs / 60);
    if (mins < 5) {
      label = `${mins}m left`;
      tone = "badge-bad";
    } else if (mins < 15) {
      label = `${mins}m left`;
      tone = "badge-warn";
    } else if (mins < 60) {
      label = `${mins}m left`;
    } else {
      const h = Math.floor(mins / 60);
      const m = mins % 60;
      label = m > 0 ? `${h}h ${m}m left` : `${h}h left`;
    }
  }

  return (
    <span
      className={clsx("badge font-mono tabular", tone, className)}
      title={`Expires at ${new Date(expiresAt!).toLocaleString("en-US")}`}
    >
      <Clock size={12} aria-hidden="true" />
      {label}
    </span>
  );
}
