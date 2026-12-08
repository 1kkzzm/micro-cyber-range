import type { ScenarioProgress } from "../api/types";

/** Neutralizes spreadsheet formula triggers before RFC 4180 CSV quoting. */
export function csvCell(value: unknown): string {
  const raw = value == null ? "" : String(value);
  const safe = /^[\t\r\n ]*[=+\-@]|^[\t\r\n]/.test(raw) ? `'${raw}` : raw;
  return `"${safe.replace(/"/g, '""')}"`;
}

export function buildProgressCsv(progress: ScenarioProgress): string {
  const headers = [
    "Username",
    "Full name",
    "Score",
    "Total points",
    "Solved count",
    "Sandbox status",
    "Due date",
    ...progress.challenges.map((c) => `${c.title} (${c.points} pts)`),
  ];
  const rows = progress.students.map((student) => {
    const solvedSet = new Set(student.solved_keys);
    return [
      student.username,
      student.full_name,
      student.score,
      progress.total_points,
      student.solved_count,
      student.sandbox_status ?? "not_started",
      student.due_at ?? "",
      ...progress.challenges.map((c) => (solvedSet.has(c.key) ? "SOLVED" : "PENDING")),
    ];
  });
  return [headers, ...rows].map((row) => row.map(csvCell).join(",")).join("\r\n");
}
