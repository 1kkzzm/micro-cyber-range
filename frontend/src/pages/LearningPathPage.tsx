import { BookOpen, CheckCircle2, ChevronDown, Flag, Map, Search } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useLearningLabEntry, useLearningPath, useLearningUpdates } from "../api/hooks";
import type { LearningChallenge } from "../api/types";
import ApiErrorBox from "../components/ApiErrorBox";
import EmptyState, { SkeletonRows } from "../components/ui/EmptyState";
import { difficultyTone, ratingStars } from "../lib/challengeMeta";
import { groupLearningChallenges } from "../lib/groupLearningChallenges";
import { learningLabLink } from "../lib/learningLinks";
import { useAuth } from "../store/auth";

export default function LearningPathPage() {
  const isStudent = useAuth((state) => state.user?.role === "student");
  const [search] = useSearchParams();
  const topic = search.get("topic");
  const [query, setQuery] = useState("");
  const path = useLearningPath();
  useLearningUpdates();
  const allTopics = groupLearningChallenges(path.data);
  const totalChallenges = allTopics.reduce((sum, group) => sum + group.challenges.length, 0);
  const totalSolved = isStudent ? allTopics.reduce((sum, group) => sum + group.challenges.filter((challenge) => challenge.solved).length, 0) : 0;
  const topics = (topic === null ? allTopics : allTopics.filter((group) => group.key === topic))
    .map((group) => ({
      ...group,
      challenges: group.challenges.filter((challenge) =>
        challenge.title.toLowerCase().includes(query.trim().toLowerCase()),
      ),
    }))
    .filter((group) => group.challenges.length > 0);

  return (
    <div className="academy-page">
      <header className="academy-hero">
        <div className="relative z-10 max-w-xl space-y-3">
          <h1>Learning path</h1>
          <p className="text-muted">Choose a topic, then open a challenge to read its instructions.</p>
          {totalChallenges > 0 && <div className="flex flex-wrap gap-2 text-sm text-muted">
            <span className="badge badge-info">{allTopics.length} {allTopics.length === 1 ? "topic" : "topics"}</span>
            <span className="badge">{totalChallenges} challenges</span>
            {isStudent && <span className="badge badge-ok">{totalSolved} solved</span>}
          </div>}
          <label className="field max-w-sm">
            <span className="sr-only">Search challenges</span>
            <span className="relative block">
              <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" size={16} aria-hidden="true" />
              <input className="input w-full pl-9" type="search" placeholder="Search challenges" maxLength={100}
                value={query} onChange={(event) => setQuery(event.target.value)} />
            </span>
          </label>
        </div>
        <div className="academy-signal" aria-hidden="true">
          <Flag size={30} className="text-accent" />
        </div>
      </header>
      <ApiErrorBox error={path.error} />
      {path.isPending && <SkeletonRows rows={3} />}
      <div className="grid items-start gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <nav aria-label="Learning topics" className="card space-y-2 lg:sticky lg:top-0">
          <h2 className="font-semibold">Topics</h2>
          <div className="flex flex-wrap gap-1 lg:flex-col">
            <Link className="academy-topic-link" to="/learning-path" aria-current={topic === null ? "page" : undefined}>
              <span className="inline-flex items-center gap-2"><Map size={15} aria-hidden="true" /> All topics</span>
            </Link>
            {allTopics.map((group) => (
              <Link key={group.key} className="academy-topic-link"
                aria-current={topic === group.key ? "page" : undefined}
                to={`/learning-path?${new URLSearchParams({ topic: group.key })}`}>
                <span className="inline-flex min-w-0 items-center gap-2 break-words">
                  <BookOpen size={14} className="flex-none" aria-hidden="true" /> {group.title}
                </span>
                <span className="tabular text-xs text-muted">{group.challenges.length}</span>
              </Link>
            ))}
          </div>
        </nav>
        <div className="min-w-0 space-y-4">
      {!!path.data && topics.length === 0 && (
        <div className="card"><EmptyState icon={Map} title={query.trim() ? "No matching challenges" : topic ? "No challenges in this topic" : isStudent ? "No assigned challenges" : "No published challenges"} /></div>
      )}
      {topics.map(({ key, title, challenges }) => {
        const solved = challenges.filter((challenge) => challenge.solved).length;
        return (
          <section key={key} aria-label={title} className="card space-y-3">
            <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
              <h2 className="text-lg font-semibold">{title}</h2>
              <p className="text-sm tabular text-muted">
                {isStudent ? `${solved}/${challenges.length} solved` : `${challenges.length} challenges`}
              </p>
            </header>
            {isStudent && <progress className="academy-progress" aria-label={`${title} progress`}
              value={solved} max={challenges.length} />}
            <ul className="divide-y divide-line">
              {challenges.map((challenge) => (
                <ChallengeRow key={challenge.id} challenge={challenge} isStudent={isStudent} />
              ))}
            </ul>
          </section>
        );
      })}
        </div>
      </div>
    </div>
  );
}

function ChallengeRow({ challenge, isStudent }: { challenge: LearningChallenge; isStudent: boolean }) {
  const [expanded, setExpanded] = useState(false);
  const detailsId = `learning-challenge-${challenge.id}`;
  return (
    <li>
      <button type="button" className="academy-challenge"
        aria-expanded={expanded} aria-controls={detailsId} onClick={() => setExpanded((open) => !open)}>
        {isStudent && challenge.solved && <CheckCircle2 size={15} className="text-ok" aria-label="Solved" />}
        <span className="min-w-32 flex-1 break-words font-medium">{challenge.title}</span>
        <span className={`badge ${difficultyTone(challenge.difficulty)} capitalize`}>{challenge.difficulty}</span>
        {challenge.rating != null && <span className="rating text-xs" aria-label={`${challenge.rating} out of 5`}>{ratingStars(challenge.rating)}</span>}
        <ChevronDown size={15} className={`transition-transform ${expanded ? "rotate-180 text-accent" : "text-muted"}`} aria-hidden="true" />
      </button>
      <div id={detailsId} hidden={!expanded}>
        {expanded && <ChallengeDetails challenge={challenge} isStudent={isStudent} />}
      </div>
    </li>
  );
}

function ChallengeDetails({ challenge, isStudent }: { challenge: LearningChallenge; isStudent: boolean }) {
  const entry = useLearningLabEntry(challenge.scenario_id);
  const details = entry.data?.scenario.challenges.find((item) => item.id === challenge.id);
  return (
    <div className="academy-challenge-content">
      <ApiErrorBox error={entry.error} />
      {entry.isPending && <SkeletonRows rows={1} />}
      {details && (
        <>
          <p className="whitespace-pre-wrap text-muted">{details.description || "No instructions were provided."}</p>
          <span className="badge">{details.points} points</span>
          {isStudent && <div>
            <Link className="btn-primary btn-sm" to={learningLabLink(challenge.scenario_id, challenge.key)}>
              {entry.data?.sandbox_id ? "Open lab" : "Go to lab"}
            </Link>
          </div>}
        </>
      )}
    </div>
  );
}
