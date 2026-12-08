import { CheckCircle2, Circle, Download, Users } from "lucide-react";
import { Link, useParams } from "react-router";
import { useScenarioProgress } from "../../api/hooks";
import ApiErrorBox from "../../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";
import StatusBadge from "../../components/ui/StatusBadge";
import { buildProgressCsv } from "../../lib/csv";

export default function ScenarioProgressPage() {
  const { scenarioId = "" } = useParams();
  const progress = useScenarioProgress(scenarioId);
  const data = progress.data;

  const downloadCsv = () => {
    if (!data || data.students.length === 0) return;
    const csv = buildProgressCsv(data);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const slug = data.title
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "") || "scenario";
    const link = document.createElement("a");
    link.href = url;
    link.download = `${slug}-progress.csv`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  const students = data?.students ?? [];
  const challenges = data?.challenges ?? [];
  const activeCount = students.filter(
    (s) => s.sandbox_status != null && s.sandbox_status !== "destroyed",
  ).length;
  const completedCount =
    challenges.length > 0
      ? students.filter((s) => s.solved_count === challenges.length).length
      : 0;
  const avgScore =
    students.length > 0
      ? Math.round(students.reduce((sum, s) => sum + s.score, 0) / students.length)
      : 0;

  return (
    <div className="mx-auto w-full max-w-6xl space-y-5">
      <PageHeader
        title={data ? `Progress: ${data.title}` : "Scenario progress"}
        description="Per-student score breakdown, active lab links, and challenge completion matrix."
        actions={
          <>
            <button
              type="button"
              className="btn-primary"
              disabled={!data || students.length === 0}
              onClick={downloadCsv}
            >
              <Download size={14} aria-hidden="true" /> Export CSV
            </button>
            <Link className="btn-ghost" to="/instructor/scenarios">
              Back to scenarios
            </Link>
          </>
        }
      />

      <ApiErrorBox error={progress.error} />
      {progress.isPending && <SkeletonRows rows={4} />}

      {data && (
        <>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              { label: "Assigned students", value: students.length },
              { label: "Active labs", value: activeCount },
              { label: "Average score", value: `${avgScore} / ${data.total_points}` },
              { label: "Full completions", value: completedCount },
            ].map(({ label, value }) => (
              <div key={label} className="card">
                <dt className="font-mono text-[11px] uppercase tracking-wider text-subtle">
                  {label}
                </dt>
                <dd className="mt-1 font-mono text-2xl font-bold tabular text-fg">{value}</dd>
              </div>
            ))}
          </dl>

          <div className="card card-flush overflow-x-auto">
            {students.length === 0 ? (
              <EmptyState icon={Users} title="No students assigned yet">
                Assign students to this published scenario to track their completion here.
              </EmptyState>
            ) : (
              <table className="data-table">
                <caption className="sr-only">Student progress matrix</caption>
                <thead>
                  <tr>
                    <th scope="col">Student</th>
                    <th scope="col">Sandbox</th>
                    <th scope="col" className="num">Score</th>
                    {challenges.map((c) => (
                      <th key={c.key} scope="col" className="num" title={c.title}>
                        <span className="font-mono">{c.key}</span>
                        <div className="font-mono text-[11px] font-normal text-subtle">
                          {c.points} pts
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {students.map((student) => {
                    const solvedSet = new Set(student.solved_keys);
                    return (
                      <tr key={student.student_id}>
                        <td>
                          <div className="font-medium text-fg">{student.username}</div>
                          {student.full_name && (
                            <div className="text-xs text-muted">{student.full_name}</div>
                          )}
                        </td>
                        <td>
                          {student.sandbox_id ? (
                            <div className="flex items-center gap-2">
                              <StatusBadge status={student.sandbox_status ?? "unknown"} />
                              <Link
                                className="link font-mono text-xs"
                                to={`/labs/${student.sandbox_id}`}
                              >
                                {student.sandbox_id.slice(0, 8)}
                              </Link>
                            </div>
                          ) : (
                            <span className="text-xs text-muted">Not started</span>
                          )}
                        </td>
                        <td className="num font-mono font-semibold text-accent">
                          {student.score}
                          <span className="font-normal text-subtle">/{data.total_points}</span>
                        </td>
                        {challenges.map((c) => {
                          const solved = solvedSet.has(c.key);
                          return (
                            <td key={c.key} className="num">
                              <span
                                className="inline-flex items-center justify-end"
                                aria-label={solved ? `${c.title}: solved` : `${c.title}: pending`}
                              >
                                {solved ? (
                                  <CheckCircle2
                                    size={15}
                                    className="text-ok"
                                    aria-hidden="true"
                                  />
                                ) : (
                                  <Circle
                                    size={14}
                                    className="text-subtle"
                                    aria-hidden="true"
                                  />
                                )}
                              </span>
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}
    </div>
  );
}
