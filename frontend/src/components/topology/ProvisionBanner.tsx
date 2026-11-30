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
      className="card flex items-center justify-between gap-3 py-2 text-sm"
    >
      {destroyed ? (
        <span className="text-rose-400">Sandbox đã bị hủy</span>
      ) : provision.phase === "running" ? (
        <>
          <span className="text-cyan-300">
            Đang khởi tạo <span className="font-mono">{provision.step ?? "…"}</span>
          </span>
          {provision.count !== undefined && (
            <span className="rounded bg-slate-800 px-2 py-0.5 font-mono text-xs text-slate-300">
              {provision.count}
            </span>
          )}
        </>
      ) : provision.phase === "done" ? (
        <span className="text-green-400">
          Khởi tạo hoàn tất{provision.seconds !== undefined ? ` (${provision.seconds}s)` : ""}
        </span>
      ) : (
        <span className="text-rose-400">Khởi tạo sandbox thất bại</span>
      )}
    </div>
  );
}
