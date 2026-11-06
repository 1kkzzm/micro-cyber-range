import { Plus } from "lucide-react";
import { Link } from "react-router";
import { useScenarios } from "../../api/hooks";
import ApiErrorBox from "../../components/ApiErrorBox";

/** TODO(LAB) [Step 4-5]: nút publish/unpublish, xóa, giao bài (assignments), import .zip. */
export default function ScenariosPage() {
  const q = useScenarios();
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Scenarios</h1>
        <Link to="/instructor/scenarios/new" className="btn-primary">
          <Plus size={14} /> Tạo từ YAML
        </Link>
      </div>
      <ApiErrorBox error={q.error} />
      <div className="card">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-400">
            <tr><th className="py-2">Slug</th><th>Tiêu đề</th><th>Độ khó</th><th>Version</th><th>Published</th></tr>
          </thead>
          <tbody>
            {q.data?.items.map((s) => (
              <tr key={s.id} className="border-t border-slate-800">
                <td className="py-2 font-mono">{s.slug}</td>
                <td>{s.title}</td>
                <td>{s.difficulty}</td>
                <td>{s.version}</td>
                <td>{s.is_published ? "✔" : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
