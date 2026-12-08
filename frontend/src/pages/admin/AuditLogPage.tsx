import { FileSearch, ShieldAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useAuditLogPage } from "../../api/hooks";
import ApiErrorBox from "../../components/ApiErrorBox";
import TablePagination from "../../components/TablePagination";
import EmptyState, { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";

const FILTERS: { label: string; prefix: string }[] = [
  { label: "All", prefix: "" },
  { label: "Anti-plagiarism", prefix: "integrity." },
  { label: "Auth", prefix: "auth." },
  { label: "Grading", prefix: "score." },
  { label: "Users", prefix: "user." },
  { label: "Assignments", prefix: "assignment." },
  { label: "Sandboxes", prefix: "sandbox." },
  { label: "Attacks", prefix: "attack." },
];

function actionBadgeClass(action: string): string {
  if (action.startsWith("integrity.") || action.includes("failed")) return "badge-bad";
  if (action.startsWith("score.")) return "badge-ok";
  return "badge-info";
}

function formatDetail(detail: Record<string, unknown>): string {
  const entries = Object.entries(detail ?? {});
  if (entries.length === 0) return "—";
  return entries
    .map(([k, v]) => `${k}=${Array.isArray(v) ? v.join(",") : String(v)}`)
    .join(" · ");
}

export default function AuditLogPage() {
  const [prefix, setPrefix] = useState("");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const timerRef = useRef<number | null>(null);

  useEffect(() => () => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
  }, []);

  const handleSearchChange = (value: string) => {
    setQInput(value);
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      setQ(value);
      setOffset(0);
    }, 250);
  };

  const audit = useAuditLogPage({
    actionPrefix: prefix || undefined,
    q: q || undefined,
    limit: 50,
    offset,
  });

  const hasFilters = Boolean(prefix || q.trim());
  const resetFilters = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setPrefix("");
    setQInput("");
    setQ("");
    setOffset(0);
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-4">
      <PageHeader
        title="Audit & integrity log"
        description="Immutable security, anti-plagiarism, authentication, grading, and administration trail."
      />

      <div className="card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5" role="group" aria-label="Event category filter">
            {FILTERS.map((f) => {
              const active = prefix === f.prefix;
              return (
                <button
                  key={f.label}
                  type="button"
                  aria-pressed={active}
                  className={active ? "btn-primary btn-sm" : "btn-ghost btn-sm"}
                  onClick={() => {
                    setPrefix(f.prefix);
                    setOffset(0);
                  }}
                >
                  {f.prefix === "integrity." && <ShieldAlert size={13} aria-hidden="true" />}
                  {f.label}
                </button>
              );
            })}
          </div>

          <div className="flex items-center gap-2">
            <input
              type="search"
              className="input w-56"
              aria-label="Search audit events"
              placeholder="Search user, action, detail…"
              maxLength={100}
              value={qInput}
              onChange={(event) => handleSearchChange(event.target.value)}
            />
            {hasFilters && (
              <button type="button" className="btn-ghost btn-sm" onClick={resetFilters}>
                Reset filters
              </button>
            )}
          </div>
        </div>
      </div>

      <ApiErrorBox error={audit.error} />
      {audit.isPending && <SkeletonRows rows={5} />}

      {audit.data && (
        <div className="card card-flush overflow-x-auto">
          {audit.data.items.length === 0 ? (
            <EmptyState
              icon={FileSearch}
              title={hasFilters ? "No matching audit entries" : "No audit entries yet"}
            >
              {hasFilters ? (
                <button type="button" className="btn-ghost btn-sm mt-2" onClick={resetFilters}>
                  Reset filters
                </button>
              ) : (
                "Events appear automatically as users authenticate, submit flags, and run labs."
              )}
            </EmptyState>
          ) : (
            <table className="data-table">
              <caption className="sr-only">Audit log entries</caption>
              <thead>
                <tr>
                  <th scope="col">Time</th>
                  <th scope="col">Actor</th>
                  <th scope="col">Action</th>
                  <th scope="col">Target</th>
                  <th scope="col">Detail</th>
                </tr>
              </thead>
              <tbody>
                {audit.data.items.map((entry) => (
                  <tr key={entry.id}>
                    <td className="whitespace-nowrap font-mono text-xs text-muted">
                      <time dateTime={entry.created_at}>
                        {new Date(entry.created_at).toLocaleString("en-US")}
                      </time>
                    </td>
                    <td className="font-mono text-xs">
                      {entry.username ?? (entry.user_id ? entry.user_id.slice(0, 8) : "System")}
                    </td>
                    <td>
                      <span className={`badge font-mono ${actionBadgeClass(entry.action)}`}>
                        {entry.action}
                      </span>
                    </td>
                    <td className="font-mono text-xs text-muted">
                      {entry.target_type
                        ? `${entry.target_type}:${entry.target_id.slice(0, 8)}`
                        : "—"}
                    </td>
                    <td className="max-w-md break-words font-mono text-xs text-muted">
                      {formatDetail(entry.detail)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <TablePagination
            data={audit.data}
            offset={offset}
            pending={audit.isPending}
            label="Audit log pages"
            onChange={setOffset}
          />
        </div>
      )}
    </div>
  );
}
