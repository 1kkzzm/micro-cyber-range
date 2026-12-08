import { Monitor, Play, RotateCcw, Square, TerminalSquare } from "lucide-react";
import { useNodeAction } from "../../api/hooks";
import { isGuacamoleConsole, type GraphNode } from "../../api/types";
import ApiErrorBox from "../ApiErrorBox";
import StatusBadge from "../ui/StatusBadge";
import LabOperationStatus from "./LabOperationStatus";
import { KIND_STYLE } from "./graphStyle";

/** Interactive Node Control Panel (Step 5): Start / Stop / Restart / Shell. */
export default function NodePanel({
  sandboxId,
  revision,
  node,
  onOpenShell,
  onOpenDesktop,
}: {
  sandboxId: string;
  revision?: number;
  node: GraphNode;
  onOpenShell: (node: string) => void;
  onOpenDesktop: (node: string) => void;
}) {
  const action = useNodeAction(sandboxId, revision);
  const status = node.status ?? "unknown";
  const canChange = node.accessible && !action.isPending && !action.tracking;
  const interfaces = node.interfaces ?? [];
  return (
    <section className="card space-y-4" aria-label={`Node ${node.label}`}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="truncate text-lg font-semibold leading-tight">{node.label}</h2>
          <div className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
            <span
              aria-hidden="true"
              className="inline-block size-2.5 rounded-sm"
              style={{ background: KIND_STYLE[node.kind]?.color }}
            />
            {node.kind}
          </div>
        </div>
        <StatusBadge status={status} />
      </div>

      {interfaces.length > 0 && (
        <table className="data-table text-xs">
          <caption className="sr-only">Network interfaces</caption>
          <thead>
            <tr>
              <th scope="col">Interface</th>
              <th scope="col">IP address</th>
              <th scope="col">Network</th>
            </tr>
          </thead>
          <tbody>
            {interfaces.map((i) => (
              <tr key={String(i.name)}>
                <td className="font-mono">{String(i.name)}</td>
                <td className="font-mono text-accent">{String(i.ip ?? "—")}</td>
                <td className="text-muted">{String(i.network)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <div className="flex flex-wrap gap-2">
        {isGuacamoleConsole(node.console) ? (
          <button
            type="button"
            className="btn-primary"
            disabled={!node.accessible || status !== "running"}
            onClick={() => onOpenDesktop(node.id)}
          >
            <Monitor size={14} /> {node.console === "ssh" ? "SSH" : "Desktop"}
          </button>
        ) : (
          <button
            className="btn-primary"
            disabled={!node.accessible || node.console === "none" || status !== "running"}
            onClick={() => onOpenShell(node.id)}
          >
            <TerminalSquare size={14} /> Shell
          </button>
        )}
        <button className="btn-ghost" disabled={!canChange || !["stopped", "error"].includes(status)}
          onClick={() => action.mutate({ node: node.id, action: "start" })}>
          <Play size={14} /> Start
        </button>
        <button className="btn-ghost" disabled={!canChange || status !== "running"}
          onClick={() => action.mutate({ node: node.id, action: "stop" })}>
          <Square size={14} /> Stop
        </button>
        <button
          className="btn-ghost"
          disabled={!canChange || status !== "running"}
          onClick={() => action.mutate({ node: node.id, action: "restart" })}
        >
          <RotateCcw size={14} /> Restart
        </button>
      </div>
      <ApiErrorBox error={action.error} />
      <LabOperationStatus operation={action.operation} tracking={action.tracking} error={action.trackingError} />
    </section>
  );
}
