import { Monitor, Play, RotateCcw, Square, TerminalSquare } from "lucide-react";
import { useNodeAction } from "../../api/hooks";
import { isGuacamoleConsole, type GraphNode } from "../../api/types";
import ApiErrorBox from "../ApiErrorBox";
import LabOperationStatus from "./LabOperationStatus";
import { KIND_STYLE, STATUS_COLOR } from "./graphStyle";

/** Interactive Node Control Panel (Step 5): Start / Stop / Restart / Shell. */
export default function NodePanel({
  sandboxId,
  node,
  onOpenShell,
  onOpenDesktop,
}: {
  sandboxId: string;
  node: GraphNode;
  onOpenShell: (node: string) => void;
  onOpenDesktop: (node: string) => void;
}) {
  const action = useNodeAction(sandboxId);
  const status = node.status ?? "unknown";
  const canChange = node.accessible && !action.isPending && !action.tracking;
  return (
    <div className="card space-y-3">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-lg font-semibold">{node.label}</div>
          <div className="text-xs" style={{ color: KIND_STYLE[node.kind]?.color }}>
            {node.kind}
          </div>
        </div>
        <span
          className="rounded-full px-2 py-0.5 text-xs"
          style={{ background: `${STATUS_COLOR[status]}33`, color: STATUS_COLOR[status] }}
        >
          {status}
        </span>
      </div>

      <table className="w-full text-xs">
        <tbody>
          {(node.interfaces ?? []).map((i) => (
            <tr key={String(i.name)} className="border-t border-slate-800">
              <td className="py-1 font-mono">{String(i.name)}</td>
              <td className="font-mono text-cyan-300">{String(i.ip ?? "—")}</td>
              <td className="text-slate-500">{String(i.network)}</td>
            </tr>
          ))}
        </tbody>
      </table>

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
    </div>
  );
}
