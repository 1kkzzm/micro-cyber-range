import { Map } from "lucide-react";
import { Link } from "react-router";
import { useLearningPath, useLearningUpdates } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import { difficultyBadge } from "../lib/badges";
import { learningLabLink } from "../lib/learningLinks";

export default function LearningPathPage() {
  const path = useLearningPath();
  useLearningUpdates();
  return (
    <div className="mx-auto w-full max-w-5xl space-y-5">
      <PageHeader
        title="Learning path"
        description="Structured modules ordered by topic with challenge completion tracking."
      />
      <ApiErrorBox error={path.error} />
      {path.isPending && <SkeletonRows rows={3} />}
      {path.data?.length === 0 && <EmptyState icon={Map} title="No assigned learning labs" />}
      {path.data?.map((topic) => {
        const challenges = topic.labs.flatMap((lab) => lab.challenges);
        const solved = challenges.filter((challenge) => challenge.solved).length;
        const pct = challenges.length > 0 ? Math.round((solved / challenges.length) * 100) : 0;
        return (
          <section key={topic.title} aria-label={topic.title} className="card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{topic.title}</h2>
              <span className="font-mono text-sm tabular text-muted">
                {solved}/{challenges.length} solved ({pct}%)
              </span>
            </div>
            <div
              role="progressbar"
              aria-label={`${topic.title} progress`}
              aria-valuemin={0}
              aria-valuemax={Math.max(challenges.length, 1)}
              aria-valuenow={solved}
              className="h-1.5 w-full overflow-hidden rounded-full bg-raised"
            >
              <div
                className="h-full bg-accent transition-[width] duration-300"
                style={{ width: `${pct}%` }}
              />
            </div>
            {topic.labs.map((lab) => (
              <article key={lab.id} className="space-y-2 rounded-panel border border-line p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="font-medium">{lab.title}</h3>
                  <Link className="btn-ghost btn-sm" to={learningLabLink(lab.id)}>
                    {lab.sandbox_id ? "Open lab" : "View lab"}
                  </Link>
                </div>
                <ul className="divide-y divide-line">
                  {lab.challenges.map((challenge) => (
                    <li key={challenge.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                      <Link className="link mr-auto" to={learningLabLink(lab.id, challenge.key)}>
                        {challenge.title}
                      </Link>
                      <span className={`badge ${difficultyBadge(challenge.difficulty)} capitalize`}>
                        {challenge.difficulty}
                      </span>
                      {challenge.rating != null && (
                        <span className="font-mono text-xs tabular text-muted">
                          {challenge.rating}/5
                        </span>
                      )}
                      {challenge.solved && <span className="badge badge-ok">Solved</span>}
                    </li>
                  ))}
                </ul>
              </article>
            ))}
          </section>
        );
      })}
    </div>
  );
}
