import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Archive, BookOpen, Plus, Upload, X } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, ApiError } from "../../api/client";
import { loadScenarioRevision, qk, useAssignments, useAssignmentStudents, useScenarios } from "../../api/hooks";
import type { Assignment, ScenarioSummary } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import LabCategories from "../../components/layout/LabCategories";
import TablePagination from "../../components/TablePagination";
import EmptyState, { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";
import StatusBadge from "../../components/ui/StatusBadge";
import { LAB_CATEGORIES, useLabCategoryFilter } from "../../lib/labCategories";

export default function ScenariosPage() {
  const { category, offset, setOffset } = useLabCategoryFilter();
  const [search] = useSearchParams();
  const archived = search.get("archived") === "true";
  const q = useScenarios(false, offset, archived ? undefined : category, archived);
  const qc = useQueryClient();
  const [assigning, setAssigning] = useState<string | null>(null);
  const assignmentScenario = q.data?.items.find((s) => s.id === assigning && s.is_published);
  const refresh = () => Promise.all([
    qc.invalidateQueries({ queryKey: qk.scenarios }),
    qc.invalidateQueries({ queryKey: qk.learning }),
  ]);
  const write = useMutation({
    mutationFn: async (action: { scenario: ScenarioSummary; op: "publish" | "delete" | "archive" | "restore" }) => {
      const { etag, scenario } = await loadScenarioRevision(action.scenario.id);
      if (scenario.version !== action.scenario.version) {
        throw new ApiError(412, "The scenario has changed. Check its current state before continuing.");
      }
      const path = `/scenarios/${scenario.id}`;
      if (action.op === "delete") return api(path, { method: "DELETE", ifMatch: etag });
      const body = action.op === "publish" ? { is_published: !scenario.is_published } : { is_archived: action.op === "archive" };
      return api(path, { method: "PATCH", ifMatch: etag, body });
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
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <PageHeader
        title={archived ? "Archived scenarios" : "Scenarios"}
        description={archived ? "Restore a scenario to edit and publish it again." : "Lab definitions students can start. Publish a scenario to make it available."}
        actions={
          <>
            <Link className="btn-ghost" to={archived ? "/instructor/scenarios" : "/instructor/scenarios?archived=true"}>
              <Archive size={14} aria-hidden="true" /> {archived ? "Active scenarios" : "Archived"}
            </Link>
            {!archived && <>
            <label className="btn-ghost has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent">
              <Upload size={14} aria-hidden="true" />
              Import YAML / JSON / ZIP
              <input
                type="file" className="sr-only" accept=".yaml,.yml,.json,.zip"
                disabled={upload.isPending}
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0];
                  if (file) upload.mutate(file);
                  event.currentTarget.value = "";
                }}
              />
            </label>
            <Link to="/instructor/scenarios/new" className="btn-primary">
              <Plus size={14} aria-hidden="true" /> Create from YAML
            </Link>
            </>}
          </>
        }
      />
      {!archived && <LabCategories base="/instructor/scenarios" active={category ?? "all"} />}
      <ApiErrorBox error={q.error ?? write.error ?? upload.error} />
      {q.isPending && <SkeletonRows rows={3} />}
      {assignmentScenario && <AssignmentPanel key={assignmentScenario.id} scenario={assignmentScenario} close={() => setAssigning(null)} />}
      {q.data?.total === 0 ? (
        <div className="card">
          <EmptyState icon={BookOpen} title={archived ? "No archived scenarios" : category ? "No scenarios in this category" : "No scenarios yet"}>
            {!archived && "Import a YAML, JSON or ZIP file, or create a scenario from YAML."}
          </EmptyState>
        </div>
      ) : (
        q.data && (
          <div className="card card-flush overflow-x-auto">
            <table className="data-table">
              <caption className="sr-only">Scenarios</caption>
              <thead>
                <tr><th scope="col">Scenario</th><th scope="col">Category</th><th scope="col">Version</th><th scope="col">Status</th><th scope="col" className="num">Actions</th></tr>
              </thead>
              <tbody>
                {q.data.items.map((s) => (
                  <tr key={s.id}>
                    <td>
                      <Link className="link" to={`/instructor/scenarios/${s.id}`}>{s.title}</Link>
                      <div className="font-mono text-xs text-muted">{s.slug}</div>
                    </td>
                    <td className="text-muted">{s.lab_category && s.lab_category !== "general" ? LAB_CATEGORIES[s.lab_category].label : "General"}</td>
                    <td className="text-muted">{s.version}</td>
                    <td>
                      {archived ? <span className="badge badge-info">Archived</span> : s.is_published
                        ? <StatusBadge status="published">Published</StatusBadge>
                        : <StatusBadge status="draft">Draft</StatusBadge>}
                    </td>
                    <td className="space-x-2 whitespace-nowrap text-right">
                      {archived ? (
                        <button className="btn-ghost btn-sm" disabled={write.isPending} onClick={() => write.mutate({ scenario: s, op: "restore" })}>Restore</button>
                      ) : <>
                      <button className="btn-ghost btn-sm" disabled={!s.is_published}
                        onClick={() => setAssigning(s.id)}>
                        {s.is_published ? "Assign" : "Publish to assign"}
                      </button>
                      <button className="btn-ghost btn-sm" disabled={write.isPending}
                        onClick={() => write.mutate({ scenario: s, op: "publish" })}>
                        {s.is_published ? "Unpublish" : "Publish"}
                      </button>
                      <button className="btn-ghost btn-sm" disabled={write.isPending}
                        onClick={() => {
                          if (window.confirm(`Archive “${s.title}” and hide it from learners?`)) write.mutate({ scenario: s, op: "archive" });
                        }}>Archive</button>
                      </>}
                      <button className="btn-danger-quiet btn-sm" disabled={write.isPending}
                        onClick={() => {
                          if (window.confirm(`Delete “${s.title}”?`)) write.mutate({ scenario: s, op: "delete" });
                        }}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <TablePagination
              data={q.data}
              offset={offset}
              onChange={setOffset}
              pending={q.isPending}
              label="Scenario pages"
            />
          </div>
        )
      )}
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
  const refresh = () => Promise.all([
    qc.invalidateQueries({ queryKey: ["assignments"] }),
    qc.invalidateQueries({ queryKey: qk.scenarios }),
    qc.invalidateQueries({ queryKey: qk.learning }),
  ]);
  const write = useMutation({
    mutationFn: (assignmentId?: string) => assignmentId
      ? api(`/assignments/${assignmentId}`, { method: "DELETE" })
      : api<Assignment[]>("/assignments", { method: "POST", body: {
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
    <section className="card space-y-4" aria-label="Assign lab">
      <div className="flex items-center justify-between gap-2">
        <h2 className="panel-title">Assign: {scenario.title}</h2>
        <button className="btn-ghost btn-sm" onClick={close}>
          <X size={14} aria-hidden="true" /> Close
        </button>
      </div>
      <ApiErrorBox error={students.error ?? roster.error ?? write.error} />
      {write.isSuccess && Array.isArray(write.data) && (
        <p className="text-sm text-ok" role="status">Lab assigned to {write.data.length} student(s).</p>
      )}
      <div className="flex flex-wrap gap-4">
        <label className="field w-full sm:w-64"><span className="field-label">Search students</span>
          <input className="input" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <label className="field w-full sm:w-64"><span className="field-label">Deadline</span>
          <input className="input" type="datetime-local" value={deadline}
            onChange={(e) => setDeadline(e.target.value)} /></label>
      </div>
      <div className="grid max-h-56 gap-1 overflow-auto rounded-control border border-line bg-canvas p-2 md:grid-cols-2">
        {students.data?.items.length === 0 && <p className="p-2 text-muted">No students found.</p>}
        {students.data?.items.map((student) => {
          const assigned = existing.get(student.id);
          const name = student.full_name ? `${student.full_name} (${student.username})` : student.username;
          return assigned ? (
            <div key={student.id} className="flex items-center justify-between gap-2 rounded px-2 py-1">
              <span className="min-w-0 truncate">{name}</span>
              <button className="btn-ghost btn-sm" disabled={write.isPending}
                onClick={() => write.mutate(assigned)}>Unassign</button>
            </div>
          ) : (
            <label key={student.id} className="check cursor-pointer rounded px-2 py-1.5 hover:bg-raised">
              <input type="checkbox" checked={selected.includes(student.id)} onChange={(e) => {
                const checked = e.target.checked;
                setSelected((previous) => checked ? [...previous, student.id]
                  : previous.filter((id) => id !== student.id));
              }} />
              <span className="min-w-0 truncate">{name}</span>
            </label>
          );
        })}
      </div>
      <button className="btn-primary" disabled={!selected.length || roster.isPending || write.isPending}
        onClick={() => write.mutate(undefined)}>Assign to {selected.length} student(s)</button>
    </section>
  );
}
