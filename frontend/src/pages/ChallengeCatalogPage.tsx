import { Flag } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useChallengeCatalog, useLearningUpdates } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import TablePagination from "../components/TablePagination";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import { difficultyBadge } from "../lib/badges";
import { learningLabLink } from "../lib/learningLinks";

export default function ChallengeCatalogPage() {
  const [filters, setFilters] = useSearchParams();
  const urlQ = filters.get("q") ?? "";
  const [prevUrlQ, setPrevUrlQ] = useState(urlQ);
  const [qInput, setQInput] = useState(urlQ);
  const timerRef = useRef<number | null>(null);

  if (urlQ !== prevUrlQ) {
    setPrevUrlQ(urlQ);
    setQInput(urlQ);
  }

  useEffect(() => () => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
  }, []);

  const parsedOffset = Number(filters.get("offset") ?? 0);
  const offset = Number.isSafeInteger(parsedOffset) && parsedOffset > 0 ? parsedOffset : 0;
  const search = new URLSearchParams();
  for (const key of ["q", "category", "difficulty", "solved"]) {
    const value = filters.get(key);
    if (value) search.set(key, value);
  }
  if (offset) search.set("offset", String(offset));
  const catalog = useChallengeCatalog(search.toString());
  useLearningUpdates();

  const changeFilter = useCallback(
    (key: string, value: string) => {
      setFilters(
        (prev) => {
          const next = new URLSearchParams(prev);
          next.delete("offset");
          if (value) next.set(key, value);
          else next.delete(key);
          return next;
        },
        { replace: true },
      );
    },
    [setFilters],
  );

  const handleSearchChange = (value: string) => {
    setQInput(value);
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    timerRef.current = window.setTimeout(() => {
      changeFilter("q", value);
    }, 250);
  };

  const hasFilters = Boolean(
    urlQ || filters.get("category") || filters.get("difficulty") || filters.get("solved"),
  );
  const resetFilters = () => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    setQInput("");
    setFilters(new URLSearchParams(), { replace: true });
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-5">
      <PageHeader
        title="Challenges"
        description="Browse challenges in your assigned labs."
        actions={
          hasFilters ? (
            <button type="button" className="btn-ghost btn-sm" onClick={resetFilters}>
              Reset filters
            </button>
          ) : undefined
        }
      />
      <div className="card grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="field"><span className="field-label">Search</span>
          <input
            className="input"
            type="search"
            maxLength={100}
            placeholder="Title or lab…"
            value={qInput}
            onChange={(event) => handleSearchChange(event.target.value)}
          />
        </label>
        <label className="field"><span className="field-label">Category</span>
          <select className="input" value={filters.get("category") ?? ""} onChange={(event) => changeFilter("category", event.target.value)}>
            <option value="">All categories</option>
            {[...new Set([...(catalog.data?.categories ?? []), filters.get("category")].filter(Boolean))].map((category) => (
              <option key={category} value={category ?? undefined}>{category}</option>
            ))}
          </select>
        </label>
        <label className="field"><span className="field-label">Difficulty</span>
          <select className="input" value={filters.get("difficulty") ?? ""} onChange={(event) => changeFilter("difficulty", event.target.value)}>
            <option value="">All levels</option><option value="easy">Easy</option>
            <option value="medium">Medium</option><option value="hard">Hard</option>
          </select>
        </label>
        <label className="field"><span className="field-label">Status</span>
          <select className="input" value={filters.get("solved") ?? ""} onChange={(event) => changeFilter("solved", event.target.value)}>
            <option value="">All statuses</option><option value="true">Solved</option><option value="false">Unsolved</option>
          </select>
        </label>
      </div>
      <ApiErrorBox error={catalog.error} />
      {catalog.isPending && <SkeletonRows rows={4} />}
      <div className="card card-flush overflow-x-auto">
        {catalog.data?.items.length ? (
          <table className="data-table">
            <caption className="sr-only">Assigned challenges</caption>
            <thead>
              <tr>
                <th scope="col">Challenge</th>
                <th scope="col">Category</th>
                <th scope="col">Difficulty</th>
                <th scope="col" className="num">Rating</th>
                <th scope="col" className="num">Solves</th>
                <th scope="col">Release date</th>
                <th scope="col">Status</th>
              </tr>
            </thead>
            <tbody>{catalog.data.items.map((challenge) => (
              <tr key={challenge.id}>
                <td><Link className="link font-medium" to={learningLabLink(challenge.scenario_id, challenge.key)}>
                  {challenge.title}</Link><div className="text-xs text-muted">{challenge.scenario_title}</div></td>
                <td>{challenge.category}</td>
                <td>
                  <span className={`badge ${difficultyBadge(challenge.difficulty)} capitalize`}>
                    {challenge.difficulty}
                  </span>
                </td>
                <td className="num font-mono tabular">{challenge.rating == null ? "—" : `${challenge.rating}/5`}</td>
                <td className="num font-mono tabular">{challenge.solves}</td>
                <td className="font-mono text-xs text-muted">
                  {challenge.release_date ? <time dateTime={challenge.release_date}>{challenge.release_date}</time> : "—"}
                </td>
                <td><span className={`badge ${challenge.solved ? "badge-ok" : "badge-info"}`}>
                  {challenge.solved ? "Solved" : "Unsolved"}</span></td>
              </tr>
            ))}</tbody>
          </table>
        ) : catalog.data && (
          <EmptyState icon={Flag} title="No matching challenges">
            {hasFilters && (
              <button type="button" className="btn-ghost btn-sm mt-2" onClick={resetFilters}>
                Reset filters
              </button>
            )}
          </EmptyState>
        )}
        <TablePagination data={catalog.data} offset={offset} pending={catalog.isPending} label="Challenge pages"
          onChange={(next) => {
            const params = new URLSearchParams(search);
            if (next) params.set("offset", String(next));
            else params.delete("offset");
            setFilters(params);
          }} />
      </div>
    </div>
  );
}
