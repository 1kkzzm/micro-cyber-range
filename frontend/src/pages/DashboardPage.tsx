import { Link, useNavigate } from "react-router";
import { useAssignments, useCreateSandbox, useSandboxAction, useSandboxes, useScenarios } from "../api/hooks";
import type { Sandbox } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import LabOperationStatus from "../components/topology/LabOperationStatus";
import { useAuth } from "../store/auth";

export default function DashboardPage() {
  const user = useAuth((s) => s.user);
  const scenarios = useScenarios();
  const sandboxes = useSandboxes(user ? `owner_id=${user.id}` : "");
  const assignments = useAssignments();
  const navigate = useNavigate();
  const create = useCreateSandbox();

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Xin chào, {user?.full_name || user?.username}</h1>

      <section className="card space-y-3">
        <h2 className="font-semibold">Sandbox của tôi</h2>
        <ApiErrorBox error={sandboxes.error} />
        {sandboxes.data?.items.map((sandbox) => <SandboxRow key={sandbox.id} sandbox={sandbox} />)}
      </section>

      <section className="card space-y-3">
        <h2 className="font-semibold">Bài lab</h2>
        <ApiErrorBox error={scenarios.error ?? assignments.error ?? create.error} />
        <div className="grid gap-3 md:grid-cols-2">
          {scenarios.data?.items.map((sc) => {
            const due = assignments.data?.find((assignment) => assignment.scenario_id === sc.id)?.due_at;
            const active = sandboxes.data?.items.find((sandbox) =>
              sandbox.scenario_id === sc.id && !["error", "destroyed"].includes(sandbox.status));
            return (
            <div key={sc.id} className="rounded-md border border-slate-800 p-3">
              <div className="font-medium">{sc.title}</div>
              <div className="text-xs text-slate-500">{sc.difficulty} · v{sc.version}</div>
              {due && <p className="text-xs text-slate-400">
                Hạn: {new Date(due).toLocaleString("vi-VN")}
                {new Date(due) < new Date() && <span className="ml-2 text-amber-300">Quá hạn</span>}
              </p>}
              {active ? (
                <Link className="btn-primary mt-3" to={`/labs/${active.id}`}>Mở lab</Link>
              ) : (
                <button className="btn-primary mt-3" disabled={create.isPending}
                  onClick={() => create.mutate(sc.id, {
                    onSuccess: (sandbox) => { void navigate(`/labs/${sandbox.id}`); },
                  })}>
                  Bắt đầu lab
                </button>
              )}
            </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}

function SandboxRow({ sandbox }: { sandbox: Sandbox }) {
  const action = useSandboxAction(sandbox.id);
  const canClose = ["pending", "running", "stopped", "error"].includes(sandbox.status);
  return (
    <div className="rounded-md border border-slate-800 p-3">
      <div className="flex items-center justify-between gap-3">
        <Link className="font-mono text-sm text-cyan-300" to={`/labs/${sandbox.id}`}>
          {sandbox.id.slice(0, 8)}
        </Link>
        <span className="ml-auto text-sm">{sandbox.status}</span>
        {canClose && (
          <button className="btn-danger" disabled={action.isPending || action.tracking}
            onClick={() => {
              if (window.confirm("Đóng sandbox và xóa trạng thái hiện tại?")) action.mutate("destroy");
            }}>Đóng lab</button>
        )}
      </div>
      {sandbox.error_message && <p className="text-sm text-rose-300">{sandbox.error_message}</p>}
      <ApiErrorBox error={action.error} />
      <LabOperationStatus operation={action.operation} tracking={action.tracking} error={action.trackingError} />
    </div>
  );
}
