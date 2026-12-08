import clsx from "clsx";
import {
  Activity,
  CheckCircle2,
  Flag,
  Lightbulb,
  Maximize2,
  Minimize2,
  Monitor,
  MousePointerClick,
  Play,
  Power,
  RotateCcw,
  ShieldAlert,
  TerminalSquare,
  X,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import {
  useAlerts,
  useChallenges,
  useRunChecks,
  useSandboxAction,
  useSubmitChallenge,
  useTopology,
} from "../api/hooks";
import { ApiError } from "../api/client";
import { isGuacamoleConsole, type SandboxEvent } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import ConfirmDialog from "../components/ui/ConfirmDialog";
import { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import StatusBadge from "../components/ui/StatusBadge";
import TtlBadge from "../components/ui/TtlBadge";
import { remainingTtlSeconds } from "../lib/ttl";
import RemoteDesktop from "../components/desktop/RemoteDesktop";
import WebTerminal from "../components/terminal/WebTerminal";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import NodePanel from "../components/topology/NodePanel";
import ProvisionBanner from "../components/topology/ProvisionBanner";
import TopologyGraph from "../components/topology/TopologyGraph";
import VpnDownload from "../components/topology/VpnDownload";
import { snapshotMatchesSandbox, useSandboxSync } from "../lib/sandboxSync";
import { useSandboxEvents } from "../lib/ws";
import { useAuth } from "../store/auth";
import AttackPanel from "./instructor/AttackPanel";
import TrafficPanel from "./instructor/TrafficPanel";

type ConsoleTab = {
  node: string;
  kind: "shell" | "desktop";
  desktopEpoch: number;
  reconnectToken?: number;
};
type ConsoleTabs = { tabs: ConsoleTab[]; active: string | null; generation?: string | null };

function removeConsole(state: ConsoleTabs, node: string): ConsoleTabs {
  const index = state.tabs.findIndex((tab) => tab.node === node);
  if (index === -1) return state;
  const tabs = state.tabs.filter((tab) => tab.node !== node);
  const active =
    state.active === node ? (tabs[index]?.node ?? tabs.at(-1)?.node ?? null) : state.active;
  return { ...state, tabs, active };
}

function formatEventTime(ts?: string): string | null {
  if (!ts || Number.isNaN(Date.parse(ts))) return null;
  return new Date(ts).toLocaleTimeString("en-US", {
    hour12: false,
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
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
  const { hash } = useLocation();
  const user = useAuth((s) => s.user);
  const isStaff = user?.role === "admin" || user?.role === "instructor";
  const alerts = useAlerts(sandboxId);
  const challenges = useChallenges(sandboxId);
  const sandboxAction = useSandboxAction(sandboxId);
  const hasTarget = challenges.data?.some((challenge) => hash === `#challenge-${challenge.key}`);
  useEffect(() => {
    if (hasTarget) document.getElementById(hash.slice(1))?.focus();
  }, [hash, hasTarget]);
  const { refetch: refreshAlerts } = alerts;
  const { refetch: refreshChallenges } = challenges;
  const topo = useTopology(sandboxId);
  const snapshot = topo.data && snapshotMatchesSandbox(topo.data, sandboxId) ? topo.data : undefined;

  const [selected, setSelected] = useState<string | null>(null);
  const [consoleTabs, setConsoleTabs] = useState<ConsoleTabs>({
    tabs: [],
    active: null,
  });
  const [consolesExpanded, setConsolesExpanded] = useState(true);
  const [consolesFullscreen, setConsolesFullscreen] = useState(false);
  const [confirmAction, setConfirmAction] = useState<"reset" | "destroy" | null>(null);
  const [ttlNow, setTtlNow] = useState(() => Date.now());

  const { state: sync, markRequested, reconcile, handleEvent } = useSandboxSync(sandboxId);
  const graph = sync.graph;
  const devices = graph?.nodes.filter((node) => node.kind !== "network") ?? [];
  const vpnNode = graph?.nodes.find((node) => node.kind === "vpn")?.id;
  const consoleAvailable = !sync.destroyed && (sync.status == null || sync.status === "running");
  const { refetchSnapshot } = topo;

  const expiresAt = snapshot?.expires_at ?? graph?.expires_at;
  const scenarioTitle = snapshot?.scenario_title ?? graph?.scenario_title;

  useEffect(() => {
    if (!expiresAt || Number.isNaN(Date.parse(expiresAt))) return;
    const id = window.setInterval(() => setTtlNow(Date.now()), 30_000);
    return () => window.clearInterval(id);
  }, [expiresAt]);

  useEffect(() => {
    if (!consolesFullscreen) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !event.defaultPrevented && !document.querySelector('[role="dialog"]')) {
        setConsolesFullscreen(false);
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [consolesFullscreen]);

  const remainingSecs = remainingTtlSeconds(expiresAt, ttlNow);
  const showExpiringWarning =
    !sync.destroyed && remainingSecs !== null && remainingSecs > 0 && remainingSecs < 15 * 60;
  const expiringLabel =
    remainingSecs !== null && remainingSecs < 60
      ? "less than 1 minute"
      : `${Math.floor((remainingSecs ?? 0) / 60)}m`;

  const onAuthExpired = useCallback(() => {
    void navigate("/login");
  }, [navigate]);

  const onEvent = useCallback(
    (e: SandboxEvent) => {
      handleEvent(e);
      if (e.type === "ids.alert") void refreshAlerts({ cancelRefetch: false });
      if (e.type === "check.result" || e.type === "challenge.solved") void refreshChallenges();
      if (
        e.type === "sandbox.destroyed" ||
        e.type === "sandbox.status" ||
        (vpnNode &&
          e.lifecycle_revision === undefined &&
          ((e.type === "node.status" && e.node === vpnNode) || e.type === "provision.failed"))
      ) {
        void refetchSnapshot();
      }
    },
    [handleEvent, refreshAlerts, refreshChallenges, refetchSnapshot, vpnNode],
  );

  const onWsReady = useCallback(() => {
    markRequested();
    void refetchSnapshot();
    void refreshChallenges();
    void refreshAlerts();
  }, [markRequested, refetchSnapshot, refreshChallenges, refreshAlerts]);

  useSandboxEvents(sandboxId, onEvent, { onReady: onWsReady, onAuthExpired });

  useEffect(() => {
    if (snapshot) reconcile(snapshot);
  }, [snapshot, topo.dataUpdatedAt, reconcile]);

  const selectedNode = useMemo(() => {
    const found = graph?.nodes.find((n) => n.id === selected);
    if (!found) return null;
    return { ...found, status: sync.statuses[found.id] ?? found.status };
  }, [graph, selected, sync.statuses]);

  const availableTabs = (state: ConsoleTabs) =>
    state.generation === sync.runtimeGeneration
      ? state.tabs.filter(
          (tab) => tab.kind === "shell" || tab.desktopEpoch === (sync.desktopEpochs.get(tab.node) ?? 0),
        )
      : [];
  const openConsole = (node: string, kind: ConsoleTab["kind"], reconnectExisting = false) => {
    setConsolesExpanded(true);
    setConsoleTabs((state) => {
      const tabs = availableTabs(state);
      const index = tabs.findIndex((tab) => tab.node === node);
      if (index === -1) {
        tabs.push({ node, kind, desktopEpoch: sync.desktopEpochs.get(node) ?? 0 });
      } else if (reconnectExisting && tabs[index].kind === "shell") {
        tabs[index] = {
          ...tabs[index],
          reconnectToken: (tabs[index].reconnectToken ?? 0) + 1,
        };
      }
      return { tabs, active: node, generation: sync.runtimeGeneration };
    });
  };

  const consoles = availableTabs(consoleTabs);
  const active = consoles.find((tab) => tab.node === consoleTabs.active)?.node ?? consoles[0]?.node;
  const showConsoles = consoleAvailable && consoles.length > 0;
  const activeFullscreen = consolesFullscreen && showConsoles;
  const openConsoleWithReset = (node: string, kind: ConsoleTab["kind"], reconnectExisting = false) => {
    if (!showConsoles) setConsolesFullscreen(false);
    openConsole(node, kind, reconnectExisting);
  };
  const actionBusy =
    sandboxAction.isPending ||
    sandboxAction.tracking ||
    ["provisioning", "stopping", "resetting", "destroying"].includes(sync.status ?? "");
  const canReset =
    !sync.destroyed &&
    sync.status != null &&
    ["running", "stopped", "error"].includes(sync.status) &&
    !actionBusy;
  const canClose = !sync.destroyed && sync.status != null && sync.status !== "destroyed";

  return (
    <div className="mx-auto grid w-full max-w-[96rem] items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(19rem,24rem)]">
      <div className="lg:col-span-2 space-y-2">
        <PageHeader
          title={scenarioTitle ?? "Lab workspace"}
          description={`Sandbox ${sandboxId.slice(0, 8)}`}
          actions={
            <>
              {expiresAt && !sync.destroyed && <TtlBadge expiresAt={expiresAt} />}
              {sync.status && <StatusBadge status={sync.status} />}
              {sync.status === "stopped" && (
                <button
                  type="button"
                  className="btn-primary btn-sm"
                  disabled={actionBusy}
                  onClick={() => sandboxAction.mutate("start")}
                >
                  <Play size={14} aria-hidden="true" /> Start lab
                </button>
              )}
              {canReset && (
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  disabled={actionBusy}
                  onClick={() => setConfirmAction("reset")}
                >
                  <RotateCcw size={14} aria-hidden="true" /> Reset lab
                </button>
              )}
              {canClose && (
                <button
                  type="button"
                  className="btn-danger-quiet btn-sm"
                  disabled={actionBusy}
                  onClick={() => setConfirmAction("destroy")}
                >
                  <Power size={14} aria-hidden="true" /> Close lab
                </button>
              )}
              <Link className="btn-ghost btn-sm" to={isStaff ? "/instructor/sandboxes" : "/"}>
                Back to labs
              </Link>
            </>
          }
        />
        <ApiErrorBox error={sandboxAction.error} />
        <LabOperationStatus
          operation={sandboxAction.operation}
          tracking={sandboxAction.tracking}
          error={sandboxAction.trackingError}
        />
        {showExpiringWarning && (
          <div className="notice notice-warn">
            This lab expires in {expiringLabel}. Save your flags or reset before closing.
          </div>
        )}
      </div>

      <div className="flex min-h-0 min-w-0 flex-col gap-4">
        <ProvisionBanner provision={sync.provision} destroyed={sync.destroyed} />
        {topo.isError && <ApiErrorBox error={topo.error} />}
        {graph && (
          <TopologyGraph
            graph={graph}
            statusOverrides={sync.statuses}
            onSelectNode={setSelected}
            height={
              devices.length === 1 && graph.edges.length === 0
                ? 160
                : showConsoles && consolesExpanded
                  ? 280
                  : 400
            }
            viewportKey={sync.destroyed ? "destroyed" : sync.provision.phase}
            layoutKey={user?.id && graph.layout_key ? `${user.id}:${graph.layout_key}` : undefined}
          />
        )}
        {!graph && !topo.isError && (
          <div
            className="card flex h-[400px] items-center justify-center text-muted"
            aria-hidden="true"
          >
            <div className="skeleton h-full w-full" />
          </div>
        )}

        {showConsoles && (
          <section
            className={clsx(
              "card card-flush flex shrink-0 flex-col overflow-hidden",
              activeFullscreen
                ? "fixed inset-3 z-40 h-auto border-line-strong shadow-[var(--shadow-pop)]"
                : consolesExpanded && "h-[clamp(15rem,48dvh,28rem)]",
            )}
            aria-label="Lab consoles"
          >
            <div className="flex shrink-0 items-center gap-1 border-b border-line pr-2">
              <div className="flex min-w-0 flex-1 gap-1 overflow-x-auto px-2 pt-2">
                {consoles.map(({ node, kind }) => (
                  <div
                    key={node}
                    data-active={active === node}
                    className={clsx(
                      "-mb-px inline-flex items-center gap-1 rounded-t-control border border-b-0 py-1 pl-3 pr-1.5 text-sm font-medium",
                      active === node
                        ? "border-line border-t-2 border-t-accent bg-surface text-fg"
                        : "border-transparent text-muted hover:text-fg",
                    )}
                  >
                    <button
                      type="button"
                      onClick={() => openConsole(node, kind)}
                      aria-current={active === node ? "true" : undefined}
                      className="inline-flex cursor-pointer items-center gap-1.5 py-0.5 font-mono"
                    >
                      {kind === "desktop" ? (
                        <Monitor size={13} aria-hidden="true" />
                      ) : (
                        <TerminalSquare size={13} aria-hidden="true" />
                      )}
                      {node}
                    </button>
                    <button
                      type="button"
                      aria-label={`Close ${kind === "desktop" ? "desktop" : "terminal"} ${node}`}
                      title={`Close ${kind === "desktop" ? "desktop" : "terminal"} ${node}`}
                      onClick={() => {
                        setConsoleTabs((s) => {
                          const next = removeConsole(s, node);
                          if (next.tabs.length === 0) setConsolesFullscreen(false);
                          return next;
                        });
                      }}
                      className="rounded p-2 text-subtle hover:bg-raised hover:text-fg"
                    >
                      <X size={14} aria-hidden="true" />
                    </button>
                  </div>
                ))}
              </div>
              <button
                type="button"
                className="btn-ghost btn-sm shrink-0"
                aria-label={activeFullscreen ? "Exit fullscreen console" : "Expand console fullscreen"}
                title={activeFullscreen ? "Exit fullscreen (Esc)" : "Fullscreen"}
                onClick={() => {
                  setConsolesExpanded(true);
                  setConsolesFullscreen((fs) => !(fs && showConsoles));
                }}
              >
                {activeFullscreen ? (
                  <Minimize2 size={14} aria-hidden="true" />
                ) : (
                  <Maximize2 size={14} aria-hidden="true" />
                )}
              </button>
              <button
                type="button"
                className="btn-ghost btn-sm shrink-0 whitespace-nowrap"
                aria-expanded={consolesExpanded}
                aria-controls="lab-console-content"
                onClick={() => {
                  setConsolesExpanded((expanded) => {
                    if (expanded) setConsolesFullscreen(false);
                    return !expanded;
                  });
                }}
              >
                {consolesExpanded ? "Hide consoles" : "Show consoles"}
              </button>
            </div>
            <div
              id="lab-console-content"
              hidden={!consolesExpanded}
              className={clsx("min-h-0 flex-1 flex-col", consolesExpanded && "flex")}
            >
              {consoles.map(({ node, kind, reconnectToken }) => {
                const target = graph?.nodes.find((item) => item.id === node);
                const canViewDesktop =
                  target &&
                  isGuacamoleConsole(target.console) &&
                  target.accessible &&
                  (sync.statuses[node] ?? target.status) === "running";
                return (
                  <div
                    key={node}
                    className={
                      node !== active
                        ? "hidden"
                        : clsx(
                            "min-h-0 min-w-0 flex-1 px-3 pb-3",
                            kind === "shell" ? "overflow-hidden" : "overflow-auto",
                          )
                    }
                  >
                    {kind === "shell" ? (
                      <WebTerminal
                        sandboxId={sandboxId}
                        node={node}
                        active={consolesExpanded && node === active}
                        nodeStatus={sync.statuses[node]}
                        reconnectSignal={reconnectToken}
                        onAuthExpired={onAuthExpired}
                      />
                    ) : canViewDesktop ? (
                      <RemoteDesktop sandboxId={sandboxId} node={node} onAuthExpired={onAuthExpired} />
                    ) : (
                      <p className="p-2 text-sm text-muted">Desktop unavailable</p>
                    )}
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>

      <aside aria-label="Lab details" className="min-w-0 space-y-4">
        {devices.length > 0 && (
          <div className="card flex items-center gap-3">
            <label htmlFor="lab-device" className="shrink-0 text-sm font-medium">
              Device
            </label>
            <select
              id="lab-device"
              className="input min-w-0"
              value={selectedNode?.id ?? ""}
              onChange={(event) => setSelected(event.target.value || null)}
            >
              <option value="">Select a device</option>
              {devices.map((node) => (
                <option key={node.id} value={node.id}>
                  {node.label}
                </option>
              ))}
            </select>
          </div>
        )}
        {selectedNode ? (
          <NodePanel
            key={selectedNode.id}
            sandboxId={sandboxId}
            revision={sync.revision}
            node={{
              ...selectedNode,
              accessible: selectedNode.accessible && consoleAvailable,
            }}
            onOpenShell={(node) => openConsoleWithReset(node, "shell", true)}
            onOpenDesktop={(node) => openConsoleWithReset(node, "desktop")}
          />
        ) : (
          <div className="card flex items-center gap-3 text-sm text-muted">
            <MousePointerClick size={18} className="flex-none text-subtle" aria-hidden="true" />
            Select a device to open its console or view its interfaces.
          </div>
        )}
        <ChallengesCard
          sandboxId={sandboxId}
          challenges={challenges}
          canGrade={isStaff}
          sandboxRunning={!sync.destroyed && (sync.status == null || sync.status === "running")}
        />
        {graph?.vpn_config_status && (
          <VpnDownload
            sandboxId={sandboxId}
            availability={
              consoleAvailable
                ? graph.vpn_config_status
                : sync.provision.phase === "running"
                  ? "pending"
                  : "unavailable"
            }
          />
        )}
        {(devices.some((node) => node.kind === "ids") || !!alerts.data?.total) && (
          <section className="card space-y-3">
            <h3 className="panel-title">
              <ShieldAlert size={16} aria-hidden="true" /> IDS alerts
              {alerts.data && alerts.data.total > 0 && (
                <span className="badge badge-warn ml-auto">{alerts.data.total}</span>
              )}
            </h3>
            <ApiErrorBox error={alerts.error} />
            {alerts.data?.total === 0 && <p className="text-muted">No alerts yet.</p>}
            <ul className="divide-y divide-line">
              {alerts.data?.items.map((alert) => (
                <li key={alert.id} className="space-y-1 py-2 text-sm first:pt-0 last:pb-0">
                  <div className="flex items-start justify-between gap-2">
                    <strong className="min-w-0 break-words font-medium">{alert.signature}</strong>
                    <span
                      className={clsx(
                        "badge",
                        alert.severity <= 1
                          ? "badge-bad"
                          : alert.severity === 2
                            ? "badge-warn"
                            : "",
                      )}
                    >
                      severity {alert.severity}
                    </span>
                  </div>
                  <div className="font-mono text-xs text-muted">
                    {alert.src_ip} → {alert.dest_ip} · {alert.proto} · SID {alert.signature_id}
                  </div>
                  <time className="text-xs text-subtle" dateTime={alert.ts}>
                    {new Date(alert.ts).toLocaleString("en-US")}
                  </time>
                </li>
              ))}
            </ul>
          </section>
        )}
        {isStaff && devices.some((node) => node.kind === "attacker") && (
          <AttackPanel sandboxId={sandboxId} events={sync.log} />
        )}
        {isStaff && devices.some((node) => node.kind === "traffic") && (
          <TrafficPanel sandboxId={sandboxId} available={sync.status === "running"} />
        )}
        <section className="card space-y-2">
          <h3 className="panel-title">
            <Activity size={16} aria-hidden="true" /> Events
          </h3>
          {sync.log.length === 0 ? (
            <p className="text-muted">No events yet.</p>
          ) : (
            <ul className="log-box max-h-48 space-y-1 overflow-auto">
              {sync.log.map((e, i) => {
                const when = formatEventTime(e.ts);
                return (
                  <li key={i}>
                    {when && <span className="mr-2 text-subtle">[{when}]</span>}
                    {e.type} {"node" in e ? e.node : ""} {"status" in e ? e.status : ""}
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </aside>

      <ConfirmDialog
        open={confirmAction !== null}
        title={confirmAction === "reset" ? "Reset lab?" : "Close lab?"}
        description={
          confirmAction === "reset"
            ? "Rebuild the sandbox from its initial configuration? Running shell sessions will restart."
            : "Close the sandbox and discard its current container and network state?"
        }
        confirmLabel={confirmAction === "reset" ? "Reset lab" : "Close lab"}
        tone="danger"
        pending={sandboxAction.isPending}
        onCancel={() => setConfirmAction(null)}
        onConfirm={() => {
          const op = confirmAction;
          setConfirmAction(null);
          if (op) sandboxAction.mutate(op);
        }}
      />
    </div>
  );
}

function ChallengesCard({
  sandboxId,
  challenges,
  canGrade,
  sandboxRunning,
}: {
  sandboxId: string;
  challenges: ReturnType<typeof useChallenges>;
  canGrade: boolean;
  sandboxRunning: boolean;
}) {
  const submit = useSubmitChallenge(sandboxId);
  const runChecks = useRunChecks(sandboxId);
  const { reset: resetRunChecks } = runChecks;
  const [flags, setFlags] = useState<Record<string, string>>({});
  const [cooldown, setCooldown] = useState(0);
  const wasCoolingRef = useRef(false);
  const [gradeTarget, setGradeTarget] = useState<{ key: string; title: string; points: number } | null>(null);

  useEffect(() => {
    if (cooldown > 0) {
      wasCoolingRef.current = true;
      const id = window.setTimeout(() => setCooldown((prev) => Math.max(0, prev - 1)), 1000);
      return () => window.clearTimeout(id);
    }
    if (wasCoolingRef.current) {
      wasCoolingRef.current = false;
      resetRunChecks();
    }
  }, [cooldown, resetRunChecks]);

  const solved = challenges.data?.filter((challenge) => challenge.solved).length ?? 0;
  const hasChecks = Boolean(challenges.data?.some((c) => c.type === "check"));

  const triggerChecks = () => {
    runChecks.mutate(undefined, {
      onSuccess: () => setCooldown(10),
      onError: (err) => {
        if (err instanceof ApiError && err.status === 429) {
          setCooldown(10);
        }
      },
    });
  };

  return (
    <section className="card space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="panel-title">
          <Flag size={16} aria-hidden="true" /> Challenges
        </h3>
        <div className="flex items-center gap-2">
          {!!challenges.data?.length && (
            <span className="text-xs tabular text-muted">
              {solved}/{challenges.data.length} solved
            </span>
          )}
          {hasChecks && (
            <button
              type="button"
              className="btn-ghost btn-sm"
              disabled={!sandboxRunning || runChecks.isPending || cooldown > 0}
              onClick={triggerChecks}
            >
              {runChecks.isPending
                ? "Checking…"
                : cooldown > 0
                  ? `Wait ${cooldown}s`
                  : "Verify checks"}
            </button>
          )}
        </div>
      </div>
      {runChecks.error && !(runChecks.error instanceof ApiError && runChecks.error.status === 429) && (
        <ApiErrorBox error={runChecks.error} />
      )}
      <ApiErrorBox error={challenges.error} />
      {challenges.isPending && <SkeletonRows rows={2} className="h-16" />}
      <ul className="divide-y divide-line">
        {challenges.data?.map((c) => {
          const checkedAt = formatEventTime(c.last_checked_at ?? undefined);
          return (
            <li
              key={c.key}
              id={`challenge-${c.key}`}
              tabIndex={-1}
              className="space-y-2 py-3 text-sm first:pt-0 last:pb-0"
            >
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
                    <Lightbulb size={13} aria-hidden="true" />
                    Hint
                  </summary>
                  <ul className="mt-1 list-disc space-y-0.5 pl-5">
                    {c.hints.map((hint, i) => (
                      <li key={i}>{hint}</li>
                    ))}
                  </ul>
                </details>
              )}
              {c.type === "flag" && !c.solved && (
                <form
                  className="flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    const flag = flags[c.key]?.trim();
                    if (flag && !submit.isPending) submit.mutate({ challenge_key: c.key, flag });
                  }}
                >
                  <input
                    className="input font-mono"
                    aria-label={`Flag for ${c.title}`}
                    maxLength={128}
                    placeholder="CR{...}"
                    value={flags[c.key] ?? ""}
                    onChange={(e) => setFlags({ ...flags, [c.key]: e.target.value })}
                  />
                  <button className="btn-primary" disabled={submit.isPending || !flags[c.key]?.trim()}>
                    Submit
                  </button>
                </form>
              )}
              {c.type === "check" && !c.solved && (c.last_detail || checkedAt) && (
                <div className="text-xs text-subtle">
                  {c.last_detail ?? "Last checked"}
                  {checkedAt && <span className="ml-1.5 font-mono">({checkedAt})</span>}
                </div>
              )}
              {canGrade && !c.solved && (
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  disabled={submit.isPending}
                  aria-label={`Award points for ${c.title}`}
                  onClick={() => setGradeTarget({ key: c.key, title: c.title, points: c.points })}
                >
                  Award points
                </button>
              )}
            </li>
          );
        })}
      </ul>
      {challenges.data?.length === 0 && <p className="text-muted">This lab has no challenges.</p>}
      {submit.data && (
        <div
          role="status"
          className={clsx(
            "notice",
            submit.data.already_solved ? "notice-info" : submit.data.correct ? "notice-ok" : "notice-bad",
          )}
        >
          {submit.data.already_solved
            ? "This challenge has already been scored."
            : submit.data.correct
              ? `${submit.variables?.flag === undefined ? "Graded" : "Correct"}. Lab score: ${submit.data.total_score} pts`
              : "Wrong flag"}
        </div>
      )}
      <ApiErrorBox error={submit.error} />
      <ConfirmDialog
        open={gradeTarget !== null}
        title="Award manual points?"
        description={
          gradeTarget
            ? `Award ${gradeTarget.points} points for “${gradeTarget.title}” to this sandbox's owner?`
            : ""
        }
        confirmLabel="Award points"
        pending={submit.isPending}
        onCancel={() => setGradeTarget(null)}
        onConfirm={() => {
          const target = gradeTarget;
          setGradeTarget(null);
          if (target) submit.mutate({ challenge_key: target.key });
        }}
      />
    </section>
  );
}
