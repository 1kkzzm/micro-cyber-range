import { ArrowRight, CheckCircle2, Map, Search } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useLearningPath, useLearningUpdates } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import { difficultyTone } from "../lib/challengeMeta";
import { learningLabLink } from "../lib/learningLinks";
import { groupLearningScenarios, SCENARIO_MODES } from "../lib/scenarioModes";
import { useAuth } from "../store/auth";

export default function LearningPathPage() {
  const isStudent = useAuth((state) => state.user?.role === "student");
  const [search] = useSearchParams();
  const [query, setQuery] = useState("");
  const path = useLearningPath();
  useLearningUpdates();
  const groups = groupLearningScenarios(path.data);
  const requestedTopic = search.get("topic");
  const topic = groups.some((group) => group.key === requestedTopic) ? requestedTopic : null;
  const needle = query.trim().toLowerCase();
  const visible = groups
    .filter((group) => !topic || topic === group.key)
    .map((group) => ({
      ...group,
      labs: group.labs.filter((lab) => lab.title.toLowerCase().includes(needle)),
    }))
    .filter((group) => group.labs.length > 0);

  return (
    <div className="academy-page">
      <header className="academy-hero">
        <div className="relative z-10 max-w-xl space-y-3">
          <h1>Learning path</h1>
          <p className="text-muted">Choose a topic, then open a scenario to work through its objectives.</p>
          <label className="field max-w-sm">
            <span className="sr-only">Search scenarios</span>
            <span className="relative block">
              <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden="true" />
              <input className="input w-full pl-9" type="search" name="scenario-search"
                placeholder="Search scenarios" value={query} maxLength={100}
                onChange={(event) => setQuery(event.target.value)} />
            </span>
          </label>
        </div>
        <div className="academy-signal" aria-hidden="true"><Map size={30} className="text-accent" /></div>
      </header>

      <ApiErrorBox error={path.error} />
      {path.isPending && <SkeletonRows rows={3} />}

      <div className="grid items-start gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <nav aria-label="Learning topics" className="card space-y-2 lg:sticky lg:top-0">
          <div className="flex flex-wrap gap-1 lg:flex-col">
            <Link className="academy-topic-link" to="/learning-path" aria-current={topic === null ? "page" : undefined}>
              All topics
            </Link>
            {groups.map(({ key, label, labs }) => (
              <Link key={key} className="academy-topic-link" to={`/learning-path?${new URLSearchParams({ topic: key })}`}
                aria-current={topic === key ? "page" : undefined}>
                <span>{label}</span>
                <span className="tabular text-xs text-muted">{labs.length}</span>
              </Link>
            ))}
          </div>
        </nav>

        <div className="min-w-0 space-y-5">
          {path.data && visible.length === 0 && (
            <div className="card"><EmptyState icon={Map}
              title={needle ? "No matching scenarios" : isStudent ? "No assigned scenarios" : "No published scenarios"} /></div>
          )}
          {visible.map(({ key, label, labs }) => (
            <section key={key} className="space-y-3" aria-labelledby={`topic-${encodeURIComponent(key)}`}>
              <h2 id={`topic-${encodeURIComponent(key)}`} className="text-lg font-semibold">{label}</h2>
              <ul className="grid gap-3 xl:grid-cols-2">
                {labs.map((lab) => {
                  const total = lab.challenges.length;
                  const solved = lab.challenges.filter((challenge) => challenge.solved).length;
                  const { label: modeLabel, icon: ModeIcon } = SCENARIO_MODES[lab.mode];
                  return (
                    <li key={lab.id}>
                      <Link className="academy-card flex h-full flex-col gap-3" to={learningLabLink(lab.id)}>
                        <div className="flex items-start justify-between gap-2">
                          <h3 className="break-words font-semibold">{lab.title}</h3>
                          <ArrowRight size={16} className="shrink-0 text-accent" aria-hidden="true" />
                        </div>
                        {lab.description && <p className="line-clamp-2 text-sm text-muted">{lab.description}</p>}
                        <div className="mt-auto flex flex-wrap items-center gap-2">
                          <span className="badge badge-info"><ModeIcon size={12} aria-hidden="true" /> {modeLabel}</span>
                          <span className={"badge capitalize " + difficultyTone(lab.difficulty)}>{lab.difficulty}</span>
                          <span className="text-xs text-muted">
                            {isStudent ? solved + "/" + total + " objectives" : total + (total === 1 ? " objective" : " objectives")}
                          </span>
                          {isStudent && total > 0 && solved === total && <CheckCircle2 size={16} className="text-ok" aria-label="Complete" />}
                        </div>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
        </div>
      </div>
    </div>
  );
}
