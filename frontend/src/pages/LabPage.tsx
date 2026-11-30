import clsx from "clsx";
import {
  Activity,
  CheckCircle2,
  Flag,
  Lightbulb,
  Loader2,
  Monitor,
  MousePointerClick,
  ShieldAlert,
  TerminalSquare,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { useAlerts, useChallenges, useSubmitFlag, useTopology } from "../api/hooks";
import type { SandboxEvent } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import { SkeletonRows } from "../components/ui/EmptyState";
import RemoteDesktop from "../components/desktop/RemoteDesktop";
import WebTerminal from "../components/terminal/WebTerminal";
import NodePanel from "../components/topology/NodePanel";
import TopologyGraph from "../components/topology/TopologyGraph";
import { type ProvisionState, snapshotMatchesSandbox, useSandboxSync } from "../lib/sandboxSync";
import { useSandboxEvents } from "../lib/ws";
import { useAuth } from "../store/auth";
import AttackPanel from "./instructor/AttackPanel";

type ConsoleTab = { node: string; kind: "shell" | "vnc" };
type ConsoleTabs = { tabs: ConsoleTab[]; active: string | null };

function removeConsole(state: ConsoleTabs, node: string): ConsoleTabs {
  const index = state.tabs.findIndex((tab) => tab.node === node);
  if (index === -1) return state;
  const tabs = state.tabs.filter((tab) => tab.node !== node);
  const active = state.active === node
    ? (tabs[index]?.node ?? tabs.at(-1)?.node ?? null)
    : state.active;
  return { tabs, active };
}

/**
 * Màn hình chính của lab: topology (trái) + node panel/challenges (phải) + terminal tabs (dưới).
 */
export default function LabPage() {
  const { sandboxId = "" } = useParams();
  // Tách key theo sandboxId để tự reset selected, terminal tabs và trạng thái khi đổi sandbox.
  return <LabWorkspace key={sandboxId} sandboxId={sandboxId} />;
}

function LabWorkspace({ sandboxId }: { sandboxId: string }) {
  const navigate = useNavigate();
  const user = useAuth((s) => s.user);
  const isStaff = user?.role === "admin" || user?.role === "instructor";
  const alerts = useAlerts(sandboxId);
  const challenges = useChallenges(sandboxId);
  const { refetch: refreshAlerts } = alerts;
  const { refetch: refreshChallenges } = challenges;
  const topo = useTopology(sandboxId);
  const snapshot = topo.data && snapshotMatchesSandbox(topo.data, sandboxId) ? topo.data : undefined;
  const graph = snapshot;

  const [selected, setSelected] = useState<string | null>(null);
  const [consoleTabs, setConsoleTabs] = useState<ConsoleTabs>({
    tabs: [],
    active: null,
  });

  const { state: sync, markRequested, reconcile, handleEvent } = useSandboxSync(sandboxId);

  const onAuthExpired = useCallback(() => {
    void navigate("/login");
  }, [navigate]);

  const onEvent = useCallback((e: SandboxEvent) => {
    handleEvent(e);
    if (e.type === "ids.alert") void refreshAlerts({ cancelRefetch: false });
    if (e.type === "check.result") void refreshChallenges();
    if (e.type === "node.status" && e.status !== "running") {
      setConsoleTabs((state) => state.tabs.some((tab) => tab.kind === "vnc" && tab.node === e.node)
        ? removeConsole(state, e.node)
        : state);
    }
    if (e.type === "sandbox.destroyed") {
      setConsoleTabs((state) => {
        const tabs = state.tabs.filter((tab) => tab.kind === "shell");
        const active = tabs.some((tab) => tab.node === state.active)
          ? state.active
          : (tabs.at(-1)?.node ?? null);
        return { tabs, active };
      });
    }
  }, [handleEvent, refreshAlerts, refreshChallenges]);

  const { refetchSnapshot } = topo;

  const onWsOpen = useCallback(() => {
    markRequested();
    void refetchSnapshot();
    void refreshChallenges();
    void refreshAlerts();
  }, [markRequested, refetchSnapshot, refreshChallenges, refreshAlerts]);

  // Transport mở trước khi server xác nhận subscribe. Lấy lại snapshot khi reconnect.
  useSandboxEvents(sandboxId, onEvent, { onOpen: onWsOpen, onAuthExpired });

  useEffect(() => {
    if (snapshot) reconcile(snapshot);
  }, [snapshot, topo.dataUpdatedAt, reconcile]);

  const selectedNode = useMemo(() => {
    const found = graph?.nodes.find((n) => n.id === selected);
    if (!found) return null;
    return { ...found, status: sync.statuses[found.id] ?? found.status };
  }, [graph, selected, sync.statuses]);

  const openConsole = (node: string, kind: ConsoleTab["kind"]) => {
    setConsoleTabs((s) => ({
      tabs: s.tabs.some((tab) => tab.node === node) ? s.tabs : [...s.tabs, { node, kind }],
      active: node,
    }));
  };

  const { tabs: consoles, active } = consoleTabs;

  return (
    <div className="grid gap-4 lg:h-full lg:grid-cols-[minmax(0,1fr)_380px]">
      <div className="flex min-h-0 min-w-0 flex-col gap-4">
        <ProvisionBanner provision={sync.provision} destroyed={sync.destroyed} />
        {topo.isError && <ApiErrorBox error={topo.error} />}
        {graph && (
          <TopologyGraph graph={graph} statusOverrides={sync.statuses} onSelectNode={setSelected}
            viewportKey={sync.destroyed ? "destroyed" : sync.provision.phase}
            layoutKey={user?.id && graph.layout_key ? `${user.id}:${graph.layout_key}` : undefined} />
        )}
        {!graph && !topo.isError && (
          <div className="card flex h-[520px] items-center justify-center text-muted" aria-hidden="true">
            <div className="skeleton h-full w-full" />
          </div>
        )}

        {consoles.length > 0 && (
          <div className="card card-flush flex min-h-[360px] flex-col">
            <div className="flex gap-1 overflow-x-auto border-b border-line px-2 pt-2">
              {consoles.map(({ node, kind }) => (
                <div
                  key={node}
                  data-active={active === node}
                  className={clsx(
                    "-mb-px inline-flex items-center gap-1 rounded-t-control border border-b-0 py-1 pl-3 pr-1.5 text-sm font-medium",
                    active === node
                      ? "border-line bg-surface text-fg"
                      : "border-transparent text-muted hover:text-fg",
                  )}
                >
                  <button
                    type="button"
                    onClick={() => setConsoleTabs((s) => ({ ...s, active: node }))}
                    aria-current={active === node ? "true" : undefined}
                    className="inline-flex cursor-pointer items-center gap-1.5 py-0.5 font-mono"
                  >
                    {kind === "vnc" ? (
                      <Monitor size={13} aria-hidden="true" />
                    ) : (
                      <TerminalSquare size={13} aria-hidden="true" />
                    )}
                    {node}
                  </button>
                  <button
                    type="button"
                    aria-label={`Close ${kind === "vnc" ? "desktop" : "terminal"} ${node}`}
                    onClick={() => setConsoleTabs((s) => removeConsole(s, node))}
                    className="rounded p-1 text-subtle hover:bg-raised hover:text-fg"
                  >
                    <X size={12} aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
            {/* Giữ phiên khi chuyển tab. */}
            {consoles.map(({ node, kind }) => {
              const target = graph?.nodes.find((item) => item.id === node);
              const canViewDesktop = !sync.destroyed && target?.console === "vnc" && target.accessible
                && (sync.statuses[node] ?? target.status) === "running";
              return (
                <div key={node} className={node === active ? "min-w-0 flex-1 px-3 pb-3" : "hidden"}>
                  {kind === "shell" ? (
                    <WebTerminal
                      sandboxId={sandboxId}
                      node={node}
                      active={node === active}
                      nodeStatus={sync.statuses[node]}
                      onAuthExpired={onAuthExpired}
                    />
                  ) : canViewDesktop ? (
                    <RemoteDesktop sandboxId={sandboxId} node={node} onAuthExpired={onAuthExpired} />
                  ) : (
                    <p role="status" className="p-2 text-sm text-muted">Desktop unavailable</p>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <aside aria-label="Lab details" className="min-w-0 space-y-4 lg:overflow-auto">
        {selectedNode ? (
          <NodePanel
            sandboxId={sandboxId}
            node={{
              ...selectedNode,
              accessible: selectedNode.accessible && !(sync.destroyed && selectedNode.console === "vnc"),
            }}
            onOpenShell={(node) => openConsole(node, "shell")}
            onOpenDesktop={(node) => openConsole(node, "vnc")}
          />
        ) : (
          <div className="card flex items-center gap-3 text-sm text-muted">
            <MousePointerClick size={18} className="flex-none text-subtle" aria-hidden="true" />
            Select a node on the diagram.
          </div>
        )}
        <ChallengesCard sandboxId={sandboxId} challenges={challenges} />
        <section className="card space-y-3">
          <h3 className="panel-title">
            <ShieldAlert size={16} aria-hidden="true" /> IDS alerts
            {alerts.data && alerts.data.total > 0 && (
              <span className="badge badge-warn ml-auto">{alerts.data.total}</span>
            )}
          </h3>
          <ApiErrorBox error={alerts.error} />
          {alerts.data?.total === 0 && <p className="text-muted">No alerts yet.</p>}
          <ul className="divide-y divide-line">{alerts.data?.items.map(alert => (
            <li key={alert.id} className="space-y-1 py-2 text-sm first:pt-0 last:pb-0">
              <div className="flex items-start justify-between gap-2">
                <strong className="min-w-0 break-words font-medium">{alert.signature}</strong>
                <span className={clsx("badge", alert.severity <= 1 ? "badge-bad" : alert.severity === 2 ? "badge-warn" : "")}>
                  severity {alert.severity}
                </span>
              </div>
              <div className="font-mono text-xs text-muted">
                {alert.src_ip} → {alert.dest_ip} · {alert.proto} · SID {alert.signature_id}
              </div>
              <time className="text-xs text-subtle" dateTime={alert.ts}>{new Date(alert.ts).toLocaleString("en-US")}</time>
            </li>
          ))}</ul>
        </section>
        {isStaff && <AttackPanel sandboxId={sandboxId} events={sync.log} />}
        <section className="card space-y-2">
          <h3 className="panel-title">
            <Activity size={16} aria-hidden="true" /> Events
          </h3>
          {sync.log.length === 0 ? (
            <p className="text-muted">No events yet.</p>
          ) : (
            <ul className="log-box max-h-48 space-y-1 overflow-auto">
              {sync.log.map((e, i) => (
                <li key={i}>{e.type} {"node" in e ? e.node : ""} {"status" in e ? e.status : ""}</li>
              ))}
            </ul>
          )}
        </section>
      </aside>
    </div>
  );
}

function ProvisionBanner({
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

function ChallengesCard({ sandboxId, challenges }: {
  sandboxId: string;
  challenges: ReturnType<typeof useChallenges>;
}) {
  const submit = useSubmitFlag(sandboxId);
  const [flags, setFlags] = useState<Record<string, string>>({});

  return (
    <section className="card space-y-3">
      <h3 className="panel-title">
        <Flag size={16} aria-hidden="true" /> Challenges
      </h3>
      <ApiErrorBox error={challenges.error} />
      {challenges.isPending && <SkeletonRows rows={2} className="h-16" />}
      <ul className="divide-y divide-line">
      {challenges.data?.map((c) => (
        <li key={c.key} className="space-y-2 py-3 text-sm first:pt-0 last:pb-0">
          <div className="flex items-start justify-between gap-3">
            <span className={clsx("flex items-center gap-1.5 font-medium", c.solved && "text-ok")}>
              {c.solved && <CheckCircle2 size={14} aria-hidden="true" />}
              {c.title}
            </span>
            <span className="badge badge-info tabular">{c.points} pts</span>
          </div>
          {c.description && <p className="text-muted">{c.description}</p>}
          {!c.solved && c.hints.length > 0 && (
            <details className="text-muted">
              <summary className="inline-flex items-center gap-1.5 font-medium text-accent">
                <Lightbulb size={13} aria-hidden="true" />Hint
              </summary>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">{c.hints.map((hint, i) => <li key={i}>{hint}</li>)}</ul>
            </details>
          )}
          {c.type === "flag" && !c.solved && (
            <form className="flex gap-2" onSubmit={(e) => {
              e.preventDefault();
              const flag = flags[c.key]?.trim();
              if (flag && !submit.isPending) submit.mutate({ challenge_key: c.key, flag });
            }}>
              <input className="input font-mono" aria-label={`Flag for ${c.title}`} maxLength={128} placeholder="CR{...}" value={flags[c.key] ?? ""}
                onChange={(e) => setFlags({ ...flags, [c.key]: e.target.value })} />
              <button className="btn-primary" disabled={submit.isPending || !flags[c.key]?.trim()}>Submit</button>
            </form>
          )}
          {c.type === "check" && !c.solved && c.last_detail && (
            <div className="text-xs text-subtle">{c.last_detail}</div>
          )}
        </li>
      ))}
      </ul>
      {challenges.data?.length === 0 && <p className="text-muted">This lab has no challenges.</p>}
      {submit.data && (
        <div role="status" className={clsx("notice", submit.data.already_solved ? "notice-info" : submit.data.correct ? "notice-ok" : "notice-bad")}>
          {submit.data.already_solved
            ? "This challenge has already been scored."
            : submit.data.correct ? `Correct! +${submit.data.points_awarded}` : "Wrong flag"}
        </div>
      )}
      <ApiErrorBox error={submit.error} />
    </section>
  );
}
