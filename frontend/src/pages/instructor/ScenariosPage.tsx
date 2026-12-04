import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api, ApiError } from "../../api/client";
import { loadScenarioRevision, qk, useAssignments, useAssignmentStudents, useScenarios } from "../../api/hooks";
import type { ScenarioSummary } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import TablePagination from "../../components/TablePagination";

export default function ScenariosPage() {
  const [offset, setOffset] = useState(0);
  const q = useScenarios(offset);
  const qc = useQueryClient();
  const [assigning, setAssigning] = useState<ScenarioSummary | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: qk.scenarios });
  const write = useMutation({
    mutationFn: async (action: { scenario: ScenarioSummary; op: "publish" | "delete" }) => {
      const { etag, scenario } = await loadScenarioRevision(action.scenario.id);
      if (scenario.version !== action.scenario.version) {
        throw new ApiError(412, "Scenario đã thay đổi. Kiểm tra lại trạng thái trước khi tiếp tục.");
      }
      const path = `/scenarios/${scenario.id}`;
      return action.op === "delete"
        ? api(path, { method: "DELETE", ifMatch: etag })
        : api(path, { method: "PATCH", ifMatch: etag, body: { is_published: !scenario.is_published } });
    },
    onError: refresh,
    onSuccess: refresh,
  });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData();
      body.set("file", file);
      return api("/scenarios/import", { method: "POST", body });
    },
    onSuccess: refresh,
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold">Scenarios</h1>
        <div className="flex flex-wrap gap-2">
          <label className="btn-ghost">
            Import YAML / ZIP
            <input
              type="file" className="sr-only" accept=".yaml,.yml,.zip"
              disabled={upload.isPending}
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                if (file) upload.mutate(file);
                event.currentTarget.value = "";
              }}
            />
          </label>
          <Link to="/instructor/scenarios/new" className="btn-primary">
            <Plus size={14} /> Tạo từ YAML
          </Link>
        </div>
      </div>
      <ApiErrorBox error={q.error ?? write.error ?? upload.error} />
      {q.data?.total === 0 && <p>Chưa có scenario.</p>}
      {assigning && <AssignmentPanel key={assigning.id} scenario={assigning} close={() => setAssigning(null)} />}
      <div className="card overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-slate-400">
            <tr><th className="py-2">Scenario</th><th>Version</th><th>Trạng thái</th><th>Thao tác</th></tr>
          </thead>
          <tbody>
            {q.data?.items.map((s) => (
              <tr key={s.id} className="border-t border-slate-800">
                <td className="py-2">
                  <Link className="text-cyan-400" to={`/instructor/scenarios/${s.id}`}>{s.title}</Link>
                  <div className="font-mono text-xs text-slate-400">{s.slug}</div>
                </td>
                <td>{s.version}</td>
                <td>{s.is_published ? "Đã công bố" : "Bản nháp"}</td>
                <td className="space-x-2">
                  <button className="btn-ghost" onClick={() => setAssigning(s)}>Giao bài</button>
                  <button className="btn-ghost" disabled={write.isPending}
                    onClick={() => write.mutate({ scenario: s, op: "publish" })}>
                    {s.is_published ? "Ẩn bài" : "Công bố"}
                  </button>
                  <button className="btn-danger" disabled={write.isPending}
                    onClick={() => {
                      if (window.confirm(`Xóa “${s.title}”?`)) write.mutate({ scenario: s, op: "delete" });
                    }}>Xóa</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <TablePagination data={q.data} offset={offset} onChange={setOffset} pending={q.isPending} />
    </div>
  );
}

function AssignmentPanel({ scenario, close }: { scenario: ScenarioSummary; close: () => void }) {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [deadline, setDeadline] = useState("");
  const students = useAssignmentStudents(q);
  const roster = useAssignments(scenario.id);
  const existing = new Map(roster.data?.map((row) => [row.student_id, row.id]));
  const refresh = () => qc.invalidateQueries({ queryKey: ["assignments"] });
  const write = useMutation({
    mutationFn: (assignmentId?: string) => assignmentId
      ? api(`/assignments/${assignmentId}`, { method: "DELETE" })
      : api("/assignments", { method: "POST", body: {
          scenario_id: scenario.id,
          student_ids: selected,
          due_at: deadline ? new Date(deadline).toISOString() : null,
        } }),
    onSuccess: () => {
      setSelected([]);
      return refresh();
    },
  });

  return (
    <section className="card space-y-3" aria-label="Giao bài">
      <div className="flex justify-between gap-2">
        <h2 className="font-semibold">Giao bài: {scenario.title}</h2>
        <button className="btn-ghost" onClick={close}>Đóng</button>
      </div>
      <ApiErrorBox error={students.error ?? roster.error ?? write.error} />
      <div className="flex flex-wrap gap-3">
        <label>Tìm sinh viên <input className="input" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <label>Hạn nộp <input className="input" type="datetime-local" value={deadline}
          onChange={(e) => setDeadline(e.target.value)} /></label>
      </div>
      <div className="grid max-h-48 gap-2 overflow-auto md:grid-cols-2">
        {students.data?.items.map((student) => {
          const assigned = existing.get(student.id);
          const name = student.full_name ? `${student.full_name} (${student.username})` : student.username;
          return assigned ? (
            <div key={student.id} className="flex items-center gap-2">
              <span>{name}</span>
              <button className="btn-ghost" disabled={write.isPending}
                onClick={() => write.mutate(assigned)}>Hủy giao</button>
            </div>
          ) : (
            <label key={student.id} className="flex items-center gap-2">
              <input type="checkbox" checked={selected.includes(student.id)} onChange={(e) => {
                const checked = e.target.checked;
                setSelected((previous) => checked ? [...previous, student.id]
                  : previous.filter((id) => id !== student.id));
              }} />
              {name}
            </label>
          );
        })}
      </div>
      <button className="btn-primary" disabled={!selected.length || roster.isPending || write.isPending}
        onClick={() => write.mutate(undefined)}>Giao cho {selected.length} sinh viên</button>
    </section>
  );
}
