import { Map } from "lucide-react";
import { Link } from "react-router";
import { useLearningPath, useLearningUpdates } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import PageHeader from "../components/ui/PageHeader";
import { learningLabLink } from "../lib/learningLinks";

export default function LearningPathPage() {
  const path = useLearningPath();
  useLearningUpdates();
  return (
    <div className="mx-auto w-full max-w-5xl space-y-5">
      <PageHeader title="Learning path" />
      <ApiErrorBox error={path.error} />
      {path.isPending && <SkeletonRows rows={3} />}
      {path.data?.length === 0 && <EmptyState icon={Map} title="No assigned learning labs" />}
      {path.data?.map((topic) => {
        const challenges = topic.labs.flatMap((lab) => lab.challenges);
        const solved = challenges.filter((challenge) => challenge.solved).length;
        return (
          <section key={topic.title} aria-label={topic.title} className="card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{topic.title}</h2>
              <span className="text-sm text-muted">{solved}/{challenges.length} solved</span>
            </div>
            <progress className="w-full" aria-label={`${topic.title} progress`} value={solved} max={challenges.length} />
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
                      <Link className="link mr-auto" to={learningLabLink(lab.id, challenge.key)}>{challenge.title}</Link>
                      <span className="capitalize text-muted">{challenge.difficulty}</span>
                      {challenge.rating != null && <span className="text-muted">{challenge.rating}/5</span>}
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
