import { BookOpen, Flame, RefreshCw, Target, TrendingUp, Trophy } from "lucide-react";
import { Link } from "react-router";
import { useLearningPath, useLearningProgress, useLearningUpdates, useScoreboard } from "../api/hooks";
import ApiErrorBox from "../components/ApiErrorBox";
import { groupLearningScenarios } from "../lib/scenarioModes";
import { useAuth } from "../store/auth";

const TIERS = [
  { min: 300, name: "Expert" },
  { min: 150, name: "Advanced" },
  { min: 50, name: "Intermediate" },
  { min: 0, name: "Beginner" },
] as const;

function tierFor(points: number) {
  return TIERS.find((tier) => points >= tier.min)?.name ?? "Beginner";
}

function initials(name: string) {
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("") || "?";
}

export default function DashboardPage() {
  const user = useAuth((s) => s.user);
  const isStudent = user?.role === "student";
  const progress = useLearningProgress(Boolean(user));
  const path = useLearningPath();
  const scoreboard = useScoreboard();
  useLearningUpdates(Boolean(user));

  const solved = progress.data?.solved ?? 0;
  const points = progress.data?.points ?? 0;
  const streak = progress.data?.streak_days ?? 0;
  const rank = scoreboard.data?.entries.find((entry) => entry.user_id === user?.id)?.rank;
  const stats = [
    { label: "Challenges solved", value: solved, icon: Target },
    { label: "Points", value: points, icon: Trophy },
    { label: "Streak", value: `${streak} ${streak === 1 ? "day" : "days"}`, icon: Flame },
    { label: "Global rank", value: rank ? `#${rank}` : "—", icon: TrendingUp },
  ];
  const topics = groupLearningScenarios(path.data).map(({ key, label, labs }) => ({
    key,
    title: label,
    total: labs.length,
    solved: labs.filter((lab) => lab.challenges.length > 0 && lab.challenges.every((challenge) => challenge.solved)).length,
  }));

  return (
    <div className="mx-auto w-full max-w-6xl space-y-8">
      <section className="academy-hero">
        <div className="relative z-10 flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
          <div className="flex items-center gap-4">
            <div
              aria-hidden="true"
              className="grid size-16 flex-none place-items-center rounded-full border border-accent/40 bg-accent/10 text-2xl font-bold text-accent"
            >
              {initials(user?.full_name || user?.username || "")}
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-bold tracking-tight">{user?.full_name || user?.username}</h1>
                <span className="badge badge-info">{tierFor(points)}</span>
                <span className="badge">{isStudent ? "Student" : user?.role === "admin" ? "Admin" : "Instructor"}</span>
              </div>
              <p className="text-sm text-muted">@{user?.username}</p>
              <p className="mt-1 text-xs text-subtle">Level {Math.max(1, Math.floor(points / 50) + 1)} · {points} XP earned</p>
            </div>
          </div>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {stats.map(({ label, value, icon: Icon }) => (
              <div key={label} className="rounded-panel border border-line bg-surface/80 px-4 py-3">
                <dt className="flex items-center gap-1.5 text-xs text-muted">
                  <Icon size={13} aria-hidden="true" /> {label}
                </dt>
                <dd className="mt-1 text-xl font-semibold tabular">{value}</dd>
              </div>
            ))}
          </dl>
        </div>
      </section>

      {isStudent && (
        <div className="flex flex-wrap gap-2">
          <Link className="btn-primary" to="/trainings"><BookOpen size={15} /> Continue learning</Link>
          <Link className="btn-ghost" to="/challenges">Browse challenges</Link>
          <button type="button" className="btn-ghost ml-auto" disabled={progress.isFetching || path.isFetching || scoreboard.isFetching}
            onClick={() => { void progress.refetch(); void path.refetch(); void scoreboard.refetch(); }}>
            <RefreshCw size={14} aria-hidden="true" /> Refresh
          </button>
        </div>
      )}
      {!isStudent && user && (
        <div className="flex flex-wrap gap-2">
          <Link className="btn-primary" to="/instructor/trainings">Open training studio</Link>
          <Link className="btn-ghost" to="/instructor/scenarios">Manage scenarios</Link>
        </div>
      )}

      <ApiErrorBox error={progress.error ?? path.error ?? scoreboard.error} />

      {!!topics.length && (
        <section className="space-y-3" aria-labelledby="learning-path">
          <div className="flex items-center justify-between gap-2">
            <h2 id="learning-path" className="panel-title">
              <BookOpen size={16} aria-hidden="true" /> {isStudent ? "Continue where you left off" : "Learning path"}
            </h2>
            {isStudent && <Link className="text-sm text-accent" to="/learning-path">View path</Link>}
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {topics.slice(0, 6).map((topic) => (
              <Link key={topic.key} className="academy-card" to={`/learning-path?${new URLSearchParams({ topic: topic.key })}`}>
                <div className="flex items-start justify-between gap-3">
                  <h3 className="font-semibold">{topic.title}</h3>
                  <span className="text-xs tabular text-muted">{isStudent ? `${topic.solved}/${topic.total} complete` : `${topic.total} scenarios`}</span>
                </div>
                {isStudent && <progress className="academy-progress" aria-label={`${topic.title} progress`}
                  value={topic.solved} max={topic.total} />}
              </Link>
            ))}
          </div>
        </section>
      )}

    </div>
  );
}
