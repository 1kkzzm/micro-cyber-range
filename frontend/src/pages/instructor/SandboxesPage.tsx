import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useAssignmentStudents, useCreateSandbox, useSandboxAction, useSandboxes, useScenarios } from "../../api/hooks";
import type { Sandbox } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import LabOperationStatus from "../../components/topology/LabOperationStatus";

export default function SandboxesPage() {
  const [scenario, setScenario] = useState("");
  const [owner, setOwner] = useState("");
  const [search, setSearch] = useState("");
  const [view, setView] = useSearchParams();
  const onlyBlocked = view.get("cleanup_blocked") === "true";
  const filters = new URLSearchParams();
  if (onlyBlocked) filters.set("cleanup_blocked", "true");
  if (scenario) filters.set("scenario_id", scenario);
  if (owner) filters.set("owner_id", owner);
  const sandboxes = useSandboxes(filters.toString());
  const scenarios = useScenarios();
  const students = useAssignmentStudents(search);
  const create = useCreateSandbox();
  const names = new Map(students.data?.items.map((student) => [student.id, student.username]));

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Sandboxes</h1>
      <ApiErrorBox error={sandboxes.error ?? scenarios.error ?? students.error ?? create.error} />
      <div className="card flex flex-wrap items-end gap-3">
        <label className="flex gap-2"><input type="checkbox" checked={onlyBlocked}
          onChange={(event) => setView(event.target.checked ? { cleanup_blocked: "true" } : {})} />
          Only show sandboxes that need cleanup</label>
        <label>Scenario <select className="input" value={scenario} onChange={(e) => setScenario(e.target.value)}>
          <option value="">All</option>
          {scenarios.data?.items.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
        <label>Search account <input className="input" value={search} onChange={(e) => {
          setSearch(e.target.value);
          setOwner("");
        }} /></label>
        <label>Student <select className="input" value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="">All</option>
          {students.data?.items.map((student) => <option key={student.id} value={student.id}>{student.username}</option>)}
        </select></label>
        <button className="btn-primary" disabled={!owner || !scenario || create.isPending}
          onClick={() => create.mutate({ scenario_id: scenario, owner_id: owner })}>Create for student</button>
        {create.data && <Link className="text-cyan-400" to={`/labs/${create.data.id}`}>Open the new sandbox</Link>}
      </div>
      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-400">
            <tr><th className="py-2">ID</th><th>Owner</th><th>Status</th><th>Provision</th><th /></tr>
          </thead>
          <tbody>{sandboxes.data?.items.map((s) => (
            <Row key={s.id} s={s} owner={names.get(s.owner_id) ?? s.owner_id.slice(0, 8)} />
          ))}</tbody>
        </table>
        {sandboxes.data?.total === 0 && <p>No sandboxes yet.</p>}
      </div>
    </div>
  );
}

function Row({ s, owner }: { s: Sandbox; owner: string }) {
  const act = useSandboxAction(s.id);
  const busy = act.isPending || act.tracking || ["provisioning", "stopping", "resetting", "destroying"].includes(s.status);
  return (
    <tr className="border-t border-slate-800">
      <td className="py-2 font-mono"><Link className="text-cyan-400" to={`/labs/${s.id}`}>{s.id.slice(0, 8)}</Link></td>
      <td>{owner}</td>
      <td>{s.status}{s.cleanup_blocked && <p className="text-amber-300">Needs cleanup</p>}</td>
      <td>{s.provision_seconds != null ? `${s.provision_seconds}s` : "—"}</td>
      <td className="space-x-1 text-right">
        <button className="btn-ghost py-1" disabled={busy || s.status !== "stopped"} onClick={() => act.mutate("start")}>Start</button>
        <button className="btn-ghost py-1" disabled={busy || s.status !== "running"} onClick={() => act.mutate("stop")}>Stop</button>
        <button className="btn-ghost py-1" disabled={busy || !["running", "stopped", "error"].includes(s.status)}
          onClick={() => { if (window.confirm("Rebuild the sandbox from its initial configuration?")) act.mutate("reset"); }}>Reset</button>
        <button className="btn-danger py-1" disabled={busy || s.status === "destroyed"}
          onClick={() => { if (window.confirm("Close the sandbox?")) act.mutate("destroy"); }}>Destroy</button>
        <ApiErrorBox error={act.error} />
        <LabOperationStatus operation={act.operation} tracking={act.tracking} error={act.trackingError} />
      </td>
    </tr>
  );
}
