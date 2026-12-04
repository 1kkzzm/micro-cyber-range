import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useAssignmentStudents, useCreateSandbox, useSandboxAction, useSandboxes, useScenarios } from "../../api/hooks";
import type { Sandbox } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import TablePagination from "../../components/TablePagination";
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
  const sandboxFilters = filters.toString();
  const scenarios = useScenarios();
  const students = useAssignmentStudents(search);
  const create = useCreateSandbox();
  const names = new Map(students.data?.items.map((student) => [student.id, student.username]));

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Sandboxes</h1>
      <ApiErrorBox error={scenarios.error ?? students.error ?? create.error} />
      <div className="card flex flex-wrap items-end gap-3">
        <label className="flex gap-2"><input type="checkbox" checked={onlyBlocked}
          onChange={(event) => setView(event.target.checked ? { cleanup_blocked: "true" } : {})} />
          Chỉ hiện sandbox cần dọn lại</label>
        <label>Scenario <select className="input" value={scenario} onChange={(e) => setScenario(e.target.value)}>
          <option value="">Tất cả</option>
          {scenarios.data?.items.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select></label>
        <label>Tìm tài khoản <input className="input" value={search} onChange={(e) => {
          setSearch(e.target.value);
          setOwner("");
        }} /></label>
        <label>Sinh viên <select className="input" value={owner} onChange={(e) => setOwner(e.target.value)}>
          <option value="">Tất cả</option>
          {students.data?.items.map((student) => <option key={student.id} value={student.id}>{student.username}</option>)}
        </select></label>
        <button className="btn-primary" disabled={!owner || !scenario || create.isPending}
          onClick={() => create.mutate({ scenario_id: scenario, owner_id: owner })}>Tạo cho sinh viên</button>
        {create.data && <Link className="text-cyan-400" to={`/labs/${create.data.id}`}>Mở sandbox vừa tạo</Link>}
      </div>
      <SandboxList key={sandboxFilters} filters={sandboxFilters} names={names} />
    </div>
  );
}

function SandboxList({ filters, names }: { filters: string; names: Map<string, string> }) {
  const [offset, setOffset] = useState(0);
  const sandboxes = useSandboxes(filters, offset);

  return (
    <>
      <ApiErrorBox error={sandboxes.error} />
      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-400">
            <tr><th className="py-2">ID</th><th>Owner</th><th>Status</th><th>Provision</th><th /></tr>
          </thead>
          <tbody>{sandboxes.data?.items.map((s) => (
            <Row key={s.id} s={s} owner={names.get(s.owner_id) ?? s.owner_id.slice(0, 8)} />
          ))}</tbody>
        </table>
        {sandboxes.data?.total === 0 && <p>Chưa có sandbox.</p>}
      </div>
      <TablePagination data={sandboxes.data} offset={offset} onChange={setOffset} pending={sandboxes.isPending} />
    </>
  );
}

function Row({ s, owner }: { s: Sandbox; owner: string }) {
  const act = useSandboxAction(s.id);
  const busy = act.isPending || act.tracking || ["provisioning", "stopping", "resetting", "destroying"].includes(s.status);
  return (
    <tr className="border-t border-slate-800">
      <td className="py-2 font-mono"><Link className="text-cyan-400" to={`/labs/${s.id}`}>{s.id.slice(0, 8)}</Link></td>
      <td>{owner}</td>
      <td>{s.status}{s.cleanup_blocked && <p className="text-amber-300">Cần dọn lại</p>}</td>
      <td>{s.provision_seconds != null ? `${s.provision_seconds}s` : "—"}</td>
      <td className="space-x-1 text-right">
        <button className="btn-ghost py-1" disabled={busy || s.status !== "stopped"} onClick={() => act.mutate("start")}>Start</button>
        <button className="btn-ghost py-1" disabled={busy || s.status !== "running"} onClick={() => act.mutate("stop")}>Stop</button>
        <button className="btn-ghost py-1" disabled={busy || !["running", "stopped", "error"].includes(s.status)}
          onClick={() => { if (window.confirm("Dựng lại cấu hình ban đầu của sandbox?")) act.mutate("reset"); }}>Reset</button>
        <button className="btn-danger py-1" disabled={busy || s.status === "destroyed"}
          onClick={() => { if (window.confirm("Đóng sandbox?")) act.mutate("destroy"); }}>Destroy</button>
        <ApiErrorBox error={act.error} />
        <LabOperationStatus operation={act.operation} tracking={act.tracking} error={act.trackingError} />
      </td>
    </tr>
  );
}
