import { CheckCircle2, Map } from "lucide-react";
import { Link } from "react-router";
import { useLearningPath, useLearningProgress, useLearningUpdates } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import { categoryTone, difficultyTone, ratingStars } from "../lib/challengeMeta";
import { learningLabLink } from "../lib/learningLinks";

export default function LearningPathPage() {
  const path = useLearningPath();
  const progress = useLearningProgress(true);
  useLearningUpdates();
  const topics = path.data ?? [];
  const all = topics.flatMap((topic) => topic.labs.flatMap((lab) => lab.challenges));
  const solved = all.filter((challenge) => challenge.solved).length;
  return (
    <div className="mx-auto w-full max-w-5xl space-y-5">
      <PageHeader
        title="Learning path"
        description="Work through a topic at a time. Every challenge lists its topic, difficulty and rating so you can pick the next step."
      />
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
        <span className="badge badge-ok">{solved}/{all.length} solved</span>
        <span className="badge badge-info">{topics.length} topics</span>
        <Link className="text-accent" to="/challenges">Browse all challenges</Link>
      </div>
      <ApiErrorBox error={path.error ?? progress.error} />
      {path.isPending && <SkeletonRows rows={3} />}
      {path.data?.length === 0 && <EmptyState icon={Map} title="No assigned learning labs" />}
      {topics.map((topic, index) => {
        const challenges = topic.labs.flatMap((lab) => lab.challenges);
        const topicSolved = challenges.filter((challenge) => challenge.solved).length;
        return (
          <section key={topic.title} aria-label={topic.title} className="card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-3">
                <span className="grid size-9 place-items-center rounded-full border border-line bg-raised font-mono text-sm text-accent">
                  {String(index + 1).padStart(2, "0")}
                </span>
                <div>
                  <h2 className="text-lg font-semibold">{topic.title}</h2>
                  <p className="text-xs text-muted">{topic.labs.length} labs · {challenges.length} challenges</p>
                </div>
              </div>
              <span className="text-sm tabular text-muted">{topicSolved}/{challenges.length} solved</span>
            </div>
            <progress className="academy-progress" aria-label={`${topic.title} progress`}
              value={topicSolved} max={Math.max(1, challenges.length)} />
            <div className="grid gap-3 md:grid-cols-2">
              {topic.labs.map((lab) => (
                <article key={lab.id} className="rounded-panel border border-line p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="font-medium">{lab.title}</h3>
                    <Link className="btn-ghost btn-sm" to={learningLabLink(lab.id)}>
                      {lab.sandbox_id ? "Open lab" : "View lab"}
                    </Link>
                  </div>
                  <ul className="mt-2 divide-y divide-line">
                    {lab.challenges.map((challenge) => (
                      <li key={challenge.id} className="flex flex-wrap items-center gap-2 py-2 text-sm">
                        <Link className="link mr-auto inline-flex items-center gap-1.5" to={learningLabLink(lab.id, challenge.key)}>
                          {challenge.solved && <CheckCircle2 size={13} className="text-ok" aria-hidden="true" />}
                          {challenge.title}
                        </Link>
                        <span className={`badge ${categoryTone(challenge.category)}`}>{challenge.category}</span>
                        <span className={`badge ${difficultyTone(challenge.difficulty)} capitalize`}>{challenge.difficulty}</span>
                        <span className="rating text-xs" title={challenge.rating ? `${challenge.rating} out of 5` : "Not rated"}>
                          {ratingStars(challenge.rating)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </article>
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}
