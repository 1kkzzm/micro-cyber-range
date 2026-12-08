import { Plus, Server } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useAssignmentStudents, useCreateSandbox, useSandboxAction, useSandboxes, useScenarios } from "../../api/hooks";
import type { Sandbox } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import TablePagination from "../../components/TablePagination";
import LabOperationStatus from "../../components/topology/LabOperationStatus";
import ConfirmDialog from "../../components/ui/ConfirmDialog";
import EmptyState, { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";
import StatusBadge from "../../components/ui/StatusBadge";
import TtlBadge from "../../components/ui/TtlBadge";

export default function SandboxesPage() {
  const [scenario, setScenario] = useState("");
  const [owner, setOwner] = useState("");
  const [search, setSearch] = useState("");
  const [showDestroyed, setShowDestroyed] = useState(false);
  const [view, setView] = useSearchParams();
  const onlyBlocked = view.get("cleanup_blocked") === "true";
  const filters = new URLSearchParams();
  if (onlyBlocked) filters.set("cleanup_blocked", "true");
  if (scenario) filters.set("scenario_id", scenario);
  if (owner) filters.set("owner_id", owner);
  const filterKey = filters.toString();
  const scenarios = useScenarios();
  const students = useAssignmentStudents(search);
  const scenarioTitles = new Map(scenarios.data?.items.map((item) => [item.id, item.title]));
  const create = useCreateSandbox();
  const names = new Map(students.data?.items.map((student) => [student.id, student.username]));

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <PageHeader
        title="Sandboxes"
        description="Every student sandbox. Filter by scenario or student, or create one on a student's behalf."
      />
      <ApiErrorBox error={scenarios.error ?? students.error ?? create.error} />
      <div className="card space-y-4">
        <div className="flex flex-wrap items-end gap-4">
          <label className="field w-full sm:w-56"><span className="field-label">Scenario</span>
            <select className="input" value={scenario} onChange={(e) => setScenario(e.target.value)}>
              <option value="">All</option>
              {scenarios.data?.items.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
            </select></label>
          <label className="field w-full sm:w-56"><span className="field-label">Search account</span>
            <input className="input" value={search} onChange={(e) => {
              setSearch(e.target.value);
              setOwner("");
            }} /></label>
          <label className="field w-full sm:w-56"><span className="field-label">Student</span>
            <select className="input" value={owner} onChange={(e) => setOwner(e.target.value)}>
              <option value="">All</option>
              {students.data?.items.map((student) => <option key={student.id} value={student.id}>{student.username}</option>)}
            </select></label>
          <button className="btn-primary" disabled={!owner || !scenario || create.isPending}
            onClick={() => create.mutate({ scenario_id: scenario, owner_id: owner })}>
            <Plus size={14} aria-hidden="true" /> Create for student
          </button>
          {create.data && <Link className="link self-center" to={`/labs/${create.data.id}`}>Open the new sandbox</Link>}
        </div>
        <label className="check"><input type="checkbox" checked={onlyBlocked}
          onChange={(event) => setView(event.target.checked ? { cleanup_blocked: "true" } : {})} />
          Only show sandboxes that need cleanup</label>
        <label className="check"><input type="checkbox" checked={showDestroyed}
          onChange={(event) => setShowDestroyed(event.target.checked)} />
          Show destroyed</label>
      </div>
      <SandboxList
        key={filterKey}
        filters={filterKey}
        showDestroyed={showDestroyed}
        names={names}
        scenarioTitles={scenarioTitles}
      />
    </div>
  );
}

function SandboxList({
  filters,
  showDestroyed,
  names,
  scenarioTitles,
}: {
  filters: string;
  showDestroyed: boolean;
  names: Map<string, string>;
  scenarioTitles: Map<string, string>;
}) {
  const [offset, setOffset] = useState(0);
  const sandboxes = useSandboxes(filters, offset);
  const visible = sandboxes.data?.items.filter((s) => showDestroyed || s.status !== "destroyed") ?? [];

  return (
    <>
      <ApiErrorBox error={sandboxes.error} />
      {sandboxes.isPending && <SkeletonRows rows={3} />}
      {sandboxes.data && (
        <div className="card card-flush overflow-x-auto">
          {visible.length === 0 ? (
            <EmptyState icon={Server} title="No sandboxes yet">
              Sandboxes appear here when students start a lab or when you create one for them.
            </EmptyState>
          ) : (
            <table className="data-table">
              <caption className="sr-only">Sandboxes</caption>
              <thead>
                <tr>
                  <th scope="col">ID</th>
                  <th scope="col">Scenario</th>
                  <th scope="col">Owner</th>
                  <th scope="col">Status</th>
                  <th scope="col">Expires</th>
                  <th scope="col">Provision</th>
                  <th scope="col"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>{visible.map((s) => (
                <Row
                  key={s.id}
                  s={s}
                  scenario={s.scenario_id ? (scenarioTitles.get(s.scenario_id) ?? s.scenario_id.slice(0, 8)) : "—"}
                  owner={names.get(s.owner_id) ?? s.owner_id.slice(0, 8)}
                />
              ))}</tbody>
            </table>
          )}
          <TablePagination
            data={sandboxes.data}
            offset={offset}
            onChange={setOffset}
            pending={sandboxes.isPending}
            label="Sandbox pages"
          />
        </div>
      )}
    </>
  );
}

function Row({ s, scenario, owner }: { s: Sandbox; scenario: string; owner: string }) {
  const act = useSandboxAction(s.id);
  const [confirmOp, setConfirmOp] = useState<"reset" | "destroy" | null>(null);
  const busy = act.isPending || act.tracking || ["provisioning", "stopping", "resetting", "destroying"].includes(s.status);
  return (
    <tr>
      <td className="font-mono"><Link className="link" to={`/labs/${s.id}`}>{s.id.slice(0, 8)}</Link></td>
      <td className="max-w-xs truncate text-sm text-fg" title={scenario}>{scenario}</td>
      <td>{owner}</td>
      <td>
        <StatusBadge status={s.status} />
        {s.cleanup_blocked && <p className="mt-1 text-xs text-warn">Needs cleanup</p>}
      </td>
      <td>{s.expires_at && s.status !== "destroyed" ? <TtlBadge expiresAt={s.expires_at} /> : <span className="text-muted">—</span>}</td>
      <td className="font-mono tabular text-muted">{s.provision_seconds != null ? `${s.provision_seconds}s` : "—"}</td>
      <td className="space-x-1 whitespace-nowrap text-right">
        <button className="btn-ghost btn-sm" disabled={busy || s.status !== "stopped"} onClick={() => act.mutate("start")}>Start</button>
        <button className="btn-ghost btn-sm" disabled={busy || s.status !== "running"} onClick={() => act.mutate("stop")}>Stop</button>
        <button className="btn-ghost btn-sm" disabled={busy || !["running", "stopped", "error"].includes(s.status)}
          onClick={() => setConfirmOp("reset")}>Reset</button>
        <button className="btn-danger-quiet btn-sm" disabled={busy || s.status === "destroyed"}
          onClick={() => setConfirmOp("destroy")}>Destroy</button>
        <div className="space-y-1 text-left"><ApiErrorBox error={act.error} />
        <LabOperationStatus operation={act.operation} tracking={act.tracking} error={act.trackingError} /></div>
        <ConfirmDialog
          open={confirmOp !== null}
          title={confirmOp === "reset" ? "Rebuild sandbox?" : "Close sandbox?"}
          description={
            confirmOp === "reset"
              ? "Rebuild the sandbox from its initial configuration?"
              : "Close the sandbox and discard its current runtime state?"
          }
          confirmLabel={confirmOp === "reset" ? "Reset" : "Destroy"}
          tone="danger"
          pending={act.isPending}
          onCancel={() => setConfirmOp(null)}
          onConfirm={() => {
            const op = confirmOp;
            setConfirmOp(null);
            if (op) act.mutate(op);
          }}
        />
      </td>
    </tr>
  );
}
