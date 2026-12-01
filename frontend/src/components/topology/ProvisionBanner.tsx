import clsx from "clsx";
import { Loader2 } from "lucide-react";
import type { ProvisionState } from "../../lib/sandboxSync";

export default function ProvisionBanner({
  provision,
  destroyed,
}: {
  provision: ProvisionState;
  destroyed: boolean;
}) {
  if (!destroyed && provision.phase === "idle") return null;

  return (
    <div
      role="status"
      aria-live="polite"
      className={clsx(
        "notice justify-between gap-3 py-2",
        destroyed || provision.phase === "failed"
          ? "notice-bad"
          : provision.phase === "done"
            ? "notice-ok"
            : "notice-warn",
      )}
    >
      {destroyed ? (
        <span>Sandbox was destroyed</span>
      ) : provision.phase === "running" ? (
        <>
          <span className="flex items-center gap-2">
            <Loader2 size={14} className="animate-spin" aria-hidden="true" />
            <span>
              Provisioning <span className="font-mono">{provision.step ?? "…"}</span>
            </span>
          </span>
          {provision.count !== undefined && (
            <span className="rounded bg-raised px-2 py-0.5 font-mono text-xs text-muted">
              {provision.count}
            </span>
          )}
        </>
      ) : provision.phase === "done" ? (
        <span>
          Provisioning complete{provision.seconds !== undefined ? ` (${provision.seconds}s)` : ""}
        </span>
      ) : (
        <span>Sandbox provisioning failed</span>
      )}
    </div>
  );
}
