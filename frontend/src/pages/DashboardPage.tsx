import { Link } from "react-router";
import { useCreateSandbox, useSandboxes, useScenarios } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import { useAuth } from "../store/auth";

/**
 * Student: bài được giao + sandbox của mình (nút "Bắt đầu lab").
 * Staff: tổng quan nhanh, link sang control panel.
 * TODO(LAB) [Step 5]: hiển thị tiến độ provision (WS provision.step) khi vừa tạo sandbox.
 */
export default function DashboardPage() {
  const user = useAuth((s) => s.user);
  const scenarios = useScenarios();
  const sandboxes = useSandboxes();
  const create = useCreateSandbox();

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold">Xin chào, {user?.full_name || user?.username}</h1>

      <section className="card space-y-3">
        <h2 className="font-semibold">Sandbox của tôi</h2>
        <ApiErrorBox error={sandboxes.error} />
        {sandboxes.data?.items.map((s) => (
          <Link key={s.id} to={`/labs/${s.id}`}
            className="flex justify-between rounded-md border border-slate-800 p-3 hover:bg-slate-800">
            <span className="font-mono text-sm">{s.id.slice(0, 8)}</span>
            <span className="text-sm text-cyan-300">{s.status}</span>
          </Link>
        ))}
      </section>

      <section className="card space-y-3">
        <h2 className="font-semibold">Bài lab</h2>
        <ApiErrorBox error={scenarios.error ?? create.error} />
        <div className="grid gap-3 md:grid-cols-2">
          {scenarios.data?.items.map((sc) => (
            <div key={sc.id} className="rounded-md border border-slate-800 p-3">
              <div className="font-medium">{sc.title}</div>
              <div className="text-xs text-slate-500">{sc.difficulty} · v{sc.version}</div>
              <button className="btn-primary mt-3" disabled={create.isPending}
                onClick={() => create.mutate(sc.id)}>
                Bắt đầu lab
              </button>
            </div>
          ))}
        </div>
      </section>

      <p className="text-sm text-slate-500">
        Dev: xem giao diện lab với dữ liệu mẫu tại <Link className="text-cyan-400" to="/labs/demo">/labs/demo</Link>
      </p>
    </div>
  );
}
