import { Link } from "react-router";
import { useSandboxAction, useSandboxes } from "../../api/hooks";
import type { Sandbox } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";

/**
 * Instructor Control Panel (Spec 3.4 #6): create/start/stop/reset/destroy/grade mọi sandbox.
 * TODO(LAB) [Step 5]: lọc theo scenario/sinh viên, cột điểm, tạo sandbox hàng loạt cho lớp.
 */
export default function SandboxesPage() {
  const q = useSandboxes();
  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-semibold">Sandboxes</h1>
      <ApiErrorBox error={q.error} />
      <div className="card">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-400">
            <tr><th className="py-2">ID</th><th>Owner</th><th>Status</th><th>Provision</th><th /></tr>
          </thead>
          <tbody>{q.data?.items.map((s) => <Row key={s.id} s={s} />)}</tbody>
        </table>
      </div>
    </div>
  );
}

function Row({ s }: { s: Sandbox }) {
  const act = useSandboxAction(s.id);
  return (
    <tr className="border-t border-slate-800">
      <td className="py-2 font-mono"><Link className="text-cyan-400" to={`/labs/${s.id}`}>{s.id.slice(0, 8)}</Link></td>
      <td className="font-mono text-xs">{s.owner_id.slice(0, 8)}</td>
      <td>{s.status}</td>
      <td>{s.provision_seconds ? `${s.provision_seconds}s` : "—"}</td>
      <td className="space-x-1 text-right">
        {(["start", "stop", "reset"] as const).map((a) => (
          <button key={a} className="btn-ghost py-1" onClick={() => act.mutate(a)}>{a}</button>
        ))}
        <button className="btn-danger py-1" onClick={() => act.mutate("destroy")}>destroy</button>
      </td>
    </tr>
  );
}
