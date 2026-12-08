import { Flag } from "lucide-react";
import { useSearchParams, Link } from "react-router";
import { useChallengeCatalog, useLearningUpdates } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import TablePagination from "../components/TablePagination";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import { learningLabLink } from "../lib/learningLinks";

export default function ChallengeCatalogPage() {
  const [filters, setFilters] = useSearchParams();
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

  const changeFilter = (key: string, value: string) => {
    const next = new URLSearchParams(filters);
    next.delete("offset");
    if (value) next.set(key, value);
    else next.delete(key);
    setFilters(next, { replace: true });
  };

  return (
    <div className="mx-auto w-full max-w-6xl space-y-5">
      <PageHeader title="Challenges" description="Browse challenges in your assigned labs." />
      <div className="card grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="field"><span className="field-label">Search</span>
          <input className="input" type="search" maxLength={100} value={filters.get("q") ?? ""}
            onChange={(event) => changeFilter("q", event.target.value)} />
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
            <thead><tr>{["Challenge", "Category", "Difficulty", "Rating", "Solves", "Release date", "Status"].map((heading) => (
              <th key={heading} scope="col">{heading}</th>
            ))}</tr></thead>
            <tbody>{catalog.data.items.map((challenge) => (
              <tr key={challenge.id}>
                <td><Link className="link font-medium" to={learningLabLink(challenge.scenario_id, challenge.key)}>
                  {challenge.title}</Link><div className="text-xs text-muted">{challenge.scenario_title}</div></td>
                <td>{challenge.category}</td><td className="capitalize">{challenge.difficulty}</td>
                <td>{challenge.rating == null ? "—" : `${challenge.rating}/5`}</td>
                <td>{challenge.solves}</td>
                <td>{challenge.release_date ? <time dateTime={challenge.release_date}>{challenge.release_date}</time> : "—"}</td>
                <td><span className={`badge ${challenge.solved ? "badge-ok" : "badge-info"}`}>
                  {challenge.solved ? "Solved" : "Unsolved"}</span></td>
              </tr>
            ))}</tbody>
          </table>
        ) : catalog.data && <EmptyState icon={Flag} title="No matching challenges" />}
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
