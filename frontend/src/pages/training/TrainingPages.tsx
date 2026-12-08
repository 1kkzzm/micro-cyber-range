import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, BookOpen, Flag, Network, Plus, Search, ShieldCheck, Users, X } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api } from "../../api/client";
import { qk, useAssignmentStudents, useLearningUpdates, useScenarios } from "../../api/hooks";
import { useTraining, useTrainings, type LabMode, type Training, type TrainingDraft, type TrainingStepInput } from "../../api/trainings";
import ApiErrorBox from "../../components/ApiErrorBox";
import TablePagination from "../../components/TablePagination";
import EmptyState, { SkeletonRows } from "../../components/ui/EmptyState";
import PageHeader from "../../components/ui/PageHeader";

const MODES = {
  ctf: { label: "CTF Practice", icon: Flag, caption: "Read evidence and solve challenges." },
  network: { label: "Network Labs", icon: Network, caption: "Configure networks and verify connectivity." },
  defense: { label: "Defense Exercises", icon: ShieldCheck, caption: "Investigate alerts and restore services." },
} satisfies Record<LabMode, { label: string; icon: typeof Flag; caption: string }>;
const DATE = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const MAX_LABS = 24;
const MAX_STUDENTS = 200;

export function TrainingsPage({ staff = false }: { staff?: boolean }) {
  const [offset, setOffset] = useState(0);
  const query = useTrainings(offset);
  const prefix = staff ? "/instructor/trainings" : "/trainings";
  return (
    <div className="academy-page">
      <header className="academy-hero">
        <div className="relative z-10 max-w-xl space-y-3">
          <span className="academy-wordmark"><BookOpen size={16} /> Range Academy</span>
          <h1>{staff ? "Training studio" : "My training"}</h1>
          <p className="max-w-md text-muted">{staff
            ? "Build a training from existing labs, enroll a roster and follow class progress."
            : "Follow the practice assigned by your instructor, from your first flag to your final investigation."}</p>
          {staff
            ? <Link className="btn-primary mt-2" to={`${prefix}/new`}><Plus size={16} /> Create training</Link>
            : <Link className="btn mt-2" to="/challenges">Browse challenges <ArrowRight size={16} /></Link>}
        </div>
      </header>
      {!staff && (
        <div className="grid gap-3 sm:grid-cols-3">
          {Object.entries(MODES).map(([key, mode]) => (
            <div key={key} className="academy-track" data-mode={key}>
              <mode.icon size={21} aria-hidden="true" />
              <div><h2 className="font-semibold">{mode.label}</h2><p className="text-sm text-muted">{mode.caption}</p></div>
            </div>
          ))}
        </div>
      )}
      <section aria-labelledby="training-list" className="space-y-4">
        <h2 id="training-list" className="text-xl font-semibold">{staff ? "Trainings" : "Assigned training"}</h2>
        <ApiErrorBox error={query.error} />
        {query.isPending && <SkeletonRows rows={2} />}
        {query.data?.total === 0 && (
          <div className="card">
            <EmptyState icon={BookOpen} title={staff ? "Create your first training" : "No training assigned yet"}>
              {staff ? "Choose labs and students, then publish the training." : "Your training will appear after your instructor publishes it."}
            </EmptyState>
          </div>
        )}
        <div className="grid gap-4 md:grid-cols-2">
          {query.data?.items.map((training) => (
            <article className="academy-card" key={training.id}>
              <div className="flex items-center justify-between gap-3">
                <span className="text-sm text-muted">{training.lab_count} {training.lab_count === 1 ? "lab" : "labs"}</span>
                {staff && <span className={training.is_published ? "badge-ok" : "badge-info"}>{training.is_published ? "Published" : "Draft"}</span>}
              </div>
              <h3 className="text-xl font-semibold">{training.title}</h3>
              {training.description && <p className="line-clamp-3 whitespace-pre-wrap text-muted">{training.description}</p>}
              <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-2">
                <span className="text-sm text-muted">{training.due_at ? `Due ${DATE.format(new Date(training.due_at))}` : "No due date"}</span>
                <Link className="btn-ghost" to={`${prefix}/${training.id}`}>Open training <ArrowRight size={16} /></Link>
              </div>
            </article>
          ))}
        </div>
        <TablePagination data={query.data} offset={offset} onChange={setOffset} pending={query.isPending} label="Training pages" />
      </section>
    </div>
  );
}

export function TrainingDetailPage({ staff = false }: { staff?: boolean }) {
  const { trainingId = "" } = useParams();
  const query = useTraining(trainingId);
  const client = useQueryClient();
  useLearningUpdates();
  const publish = useMutation({
    mutationFn: () => api<Training>(`/trainings/${trainingId}/publish`, { method: "POST" }),
    onSuccess: (training) => {
      client.setQueryData([...qk.learning, "training", trainingId], training);
      void client.invalidateQueries({ queryKey: qk.learning });
    },
  });
  const training = query.data;
  const next = training?.labs.find((lab) => lab.available && lab.solved < lab.total);
  const completed = training?.labs.filter((lab) => lab.total > 0 && lab.solved >= lab.total).length ?? 0;
  return (
    <div className="academy-page">
      <Link className="btn-ghost self-start" to={staff ? "/instructor/trainings" : "/trainings"}><ArrowLeft size={16} /> All training</Link>
      <ApiErrorBox error={query.error ?? publish.error} />
      {query.isPending && <SkeletonRows rows={3} />}
      {training && (
        <>
          <header className="academy-hero">
            <div className="relative z-10 max-w-2xl space-y-3">
              <h1>{training.title}</h1>
              {training.description && <p className="whitespace-pre-wrap text-muted">{training.description}</p>}
              <p className="text-sm text-muted">{training.due_at ? `Due ${DATE.format(new Date(training.due_at))}` : "No due date"}</p>
              {staff ? (
                <div className="flex flex-wrap items-center gap-2">
                  <span className={training.is_published ? "badge-ok" : "badge-info"}>{training.is_published ? "Published" : "Draft"}</span>
                  {!training.is_published && (
                    <>
                      <Link className="btn" to={`/instructor/trainings/${training.id}/edit`}>Edit draft</Link>
                      <button className="btn-primary" disabled={publish.isPending || training.labs.length === 0 || training.roster.length === 0}
                        onClick={() => {
                          if (window.confirm("Publish this training and grant access to the selected roster? The published lab order and roster are locked.")) publish.mutate();
                        }}>Publish training</button>
                    </>
                  )}
                </div>
              ) : (
                <div className="space-y-2">
                  <span className="text-sm font-medium">{completed} of {training.lab_count} labs completed</span>
                  <progress className="academy-progress" aria-label="Training completion" value={completed} max={Math.max(1, training.lab_count)} />
                  {next && <Link className="btn-primary" to={trainingLabLink(training.id, next)}>Continue training <ArrowRight size={16} /></Link>}
                </div>
              )}
            </div>
          </header>
          <section aria-labelledby="training-labs" className="space-y-3">
            <h2 className="text-xl font-semibold" id="training-labs">Lab sequence</h2>
            {training.labs.length === 0 && <p className="card text-muted">Add your first lab in the training editor.</p>}
            <ol className="space-y-3">
              {training.labs.map((lab, index) => {
                const mode = MODES[lab.mode];
                const complete = lab.total > 0 && lab.solved >= lab.total;
                return (
                  <li className="academy-step" key={lab.scenario_id} data-mode={lab.mode}>
                    <span className="academy-step-index" aria-label={`Step ${index + 1}`}>{index + 1}</span>
                    <mode.icon size={22} className="academy-mode-icon" aria-hidden="true" />
                    <div className="min-w-0 flex-1">
                      <p className="text-xs text-muted">{mode.label} · {lab.difficulty}</p>
                      <h3 className="break-words font-semibold">{lab.title}</h3>
                    </div>
                    {!staff && <span className="text-sm text-muted">{lab.solved}/{lab.total} solved</span>}
                    {staff ? (
                      <Link className="btn-ghost" to={`/instructor/scenarios/${lab.scenario_id}`}>View scenario</Link>
                    ) : lab.available ? (
                      <Link className="btn" to={trainingLabLink(training.id, lab)}>{complete ? "Review" : lab.started ? "Open lab" : "View lab"}</Link>
                    ) : <span className="badge-info">Unavailable</span>}
                  </li>
                );
              })}
            </ol>
          </section>
          {staff && <RosterProgress training={training} />}
        </>
      )}
    </div>
  );
}

function trainingLabLink(trainingId: string, lab: TrainingStepInput) {
  const search = new URLSearchParams({ mode: lab.mode, training: trainingId });
  return `/learning/labs/${lab.scenario_id}?${search}`;
}

function RosterProgress({ training }: { training: Training }) {
  return (
    <section aria-labelledby="roster-progress" className="space-y-3">
      <h2 id="roster-progress" className="text-xl font-semibold">Roster and progress</h2>
      {training.roster.length === 0 ? <p className="card text-muted">The roster is empty.</p> : (
        <div className="card card-flush overflow-x-auto">
          <table className="w-full min-w-[29rem] text-left">
            <thead className="border-b border-line text-sm text-muted">
              <tr><th className="p-3">Student</th><th className="p-3">Labs started</th><th className="p-3">Labs complete</th><th className="p-3">Challenges solved</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {training.roster.map((student) => (
                <tr key={student.id}>
                  <th scope="row" className="p-3 text-left font-medium">{student.full_name || student.username}
                    {student.full_name && <span className="ml-2 text-xs text-muted">@{student.username}</span>}
                  </th>
                  <td className="p-3">{student.started}/{training.lab_count}</td>
                  <td className="p-3">{student.complete}/{training.lab_count}</td>
                  <td className="p-3">{student.solved}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function NewTrainingPage() {
  return <TrainingEditor />;
}

export function EditTrainingPage() {
  const { trainingId = "" } = useParams();
  const query = useTraining(trainingId);
  if (query.isPending) return <SkeletonRows rows={3} />;
  if (query.error || !query.data) return <ApiErrorBox error={query.error} />;
  if (query.data.is_published) return <TrainingDetailPage staff />;
  return <TrainingEditor key={trainingId} initial={query.data} />;
}

function localDate(value: string | null | undefined) {
  if (!value) return "";
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function TrainingEditor({ initial }: { initial?: Training }) {
  const [title, setTitle] = useState(initial?.title ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [dueAt, setDueAt] = useState(localDate(initial?.due_at));
  const [steps, setSteps] = useState<(TrainingStepInput & { title: string })[]>(initial?.labs ?? []);
  const [roster, setRoster] = useState(() => initial?.roster.map((student) => ({
    id: student.id, username: student.username, full_name: student.full_name,
  })) ?? []);
  const [filter, setFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const scenarios = useScenarios(false, offset);
  const students = useAssignmentStudents(filter.trim());
  const navigate = useNavigate();
  const client = useQueryClient();
  const save = useMutation({
    mutationFn: (body: TrainingDraft) => api<Training>(initial ? `/trainings/${initial.id}` : "/trainings", {
      method: initial ? "PUT" : "POST", body,
    }),
    onSuccess: (training) => {
      client.setQueryData([...qk.learning, "training", training.id], training);
      void client.invalidateQueries({ queryKey: qk.learning });
      void navigate(`/instructor/trainings/${training.id}`);
    },
  });

  function move(index: number, delta: number) {
    setSteps((current) => {
      const next = [...current];
      const target = index + delta;
      if (target >= 0 && target < next.length) [next[index], next[target]] = [next[target], next[index]];
      return next;
    });
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (save.isPending || !title.trim()) return;
    save.mutate({
      title: title.trim(), description: description.trim(),
      due_at: dueAt ? new Date(dueAt).toISOString() : null,
      labs: steps.map(({ scenario_id, mode }) => ({ scenario_id, mode })),
      student_ids: roster.map(({ id }) => id),
    });
  }

  const availableScenarios = scenarios.data?.items.filter((scenario) =>
    scenario.is_published && !steps.some((step) => step.scenario_id === scenario.id),
  ) ?? [];

  return (
    <form className="academy-page" onSubmit={submit}>
      <Link className="btn-ghost self-start" to={initial ? `/instructor/trainings/${initial.id}` : "/instructor/trainings"}>
        <ArrowLeft size={16} /> {initial ? "Training overview" : "Training studio"}
      </Link>
      <PageHeader title={initial ? "Edit training" : "Create training"} description="Choose a sequence of published labs and enroll students in one training." />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <div className="space-y-4">
          <section aria-labelledby="training-info" className="card space-y-3">
            <h2 className="panel-title" id="training-info"><BookOpen size={17} /> Training details</h2>
            <label className="field"><span className="field-label">Title</span>
              <input className="input" value={title} required maxLength={120} onChange={(event) => setTitle(event.target.value)} />
            </label>
            <label className="field"><span className="field-label">Description</span>
              <textarea className="input min-h-24 resize-y" value={description} maxLength={3000} onChange={(event) => setDescription(event.target.value)} />
            </label>
            <label className="field"><span className="field-label">Due date (optional, local time)</span>
              <input type="datetime-local" className="input" value={dueAt} onChange={(event) => setDueAt(event.target.value)} />
            </label>
          </section>
          <section aria-labelledby="lab-selection" className="card space-y-3">
            <h2 className="panel-title" id="lab-selection"><Network size={17} /> Lab sequence</h2>
            <ol className="space-y-2">
              {steps.map((step, index) => (
                <li key={step.scenario_id} className="flex flex-wrap items-center gap-2 rounded-control border border-line bg-canvas p-2">
                  <span className="text-xs text-muted">{index + 1}</span>
                  <span className="min-w-32 flex-1 font-medium">{step.title}</span>
                  <select aria-label={`Layout for ${step.title}`} className="input w-auto" value={step.mode}
                    onChange={(event) => {
                      const mode = event.target.value as LabMode;
                      setSteps((current) => current.map((row) => row.scenario_id === step.scenario_id ? { ...row, mode } : row));
                    }}>
                    {Object.entries(MODES).map(([key, value]) => <option key={key} value={key}>{value.label}</option>)}
                  </select>
                  <button type="button" className="btn-ghost btn-sm" aria-label={`Move ${step.title} up`} disabled={index === 0} onClick={() => move(index, -1)}><ArrowUp size={15} /></button>
                  <button type="button" className="btn-ghost btn-sm" aria-label={`Move ${step.title} down`} disabled={index === steps.length - 1} onClick={() => move(index, 1)}><ArrowDown size={15} /></button>
                  <button type="button" className="btn-ghost btn-sm" aria-label={`Remove ${step.title}`}
                    onClick={() => setSteps((current) => current.filter((row) => row.scenario_id !== step.scenario_id))}><X size={15} /></button>
                </li>
              ))}
            </ol>
            <ApiErrorBox error={scenarios.error} />
            <div className="max-h-48 divide-y divide-line overflow-auto">
              {availableScenarios.map((scenario) => (
                <div className="flex items-center justify-between gap-3 py-2" key={scenario.id}>
                  <span>{scenario.title}</span>
                  <button type="button" className="btn-ghost btn-sm" aria-label={`Add ${scenario.title}`} disabled={steps.length >= MAX_LABS}
                    onClick={() => setSteps((current) => [...current, { scenario_id: scenario.id, title: scenario.title, mode: "network" }])}>
                    <Plus size={15} /> Add
                  </button>
                </div>
              ))}
              {!scenarios.isPending && !availableScenarios.length && <p className="py-2 text-muted">No more published scenarios on this page.</p>}
            </div>
            <TablePagination data={scenarios.data} offset={offset} onChange={setOffset} pending={scenarios.isPending} label="Scenario pages" />
          </section>
        </div>
        <section aria-labelledby="roster-selection" className="card space-y-3">
          <h2 id="roster-selection" className="panel-title"><Users size={17} /> Roster <span className="text-muted">({roster.length})</span></h2>
          <div className="flex max-h-32 flex-wrap gap-1.5 overflow-auto">
            {roster.map((student) => (
              <button type="button" key={student.id} className="btn btn-sm" aria-label={`Remove ${student.username}`}
                onClick={() => setRoster((current) => current.filter((row) => row.id !== student.id))}>
                {student.username} <X size={13} />
              </button>
            ))}
          </div>
          <label className="field"><span className="field-label flex items-center gap-1"><Search size={14} /> Find students</span>
            <input className="input" value={filter} maxLength={100} placeholder="Search by username" onChange={(event) => setFilter(event.target.value)} />
          </label>
          <ApiErrorBox error={students.error} />
          <div className="max-h-80 divide-y divide-line overflow-auto">
            {students.data?.items.map((student) => {
              const checked = roster.some((entry) => entry.id === student.id);
              return (
                <label className="flex cursor-pointer items-center gap-2 py-2" key={student.id}>
                  <input className="accent-accent" type="checkbox" checked={checked} disabled={!checked && roster.length >= MAX_STUDENTS}
                    onChange={() => setRoster((current) => checked ? current.filter((row) => row.id !== student.id) : [...current, student])} />
                  <span className="min-w-0 truncate">{student.username}{student.full_name ? ` · ${student.full_name}` : ""}</span>
                </label>
              );
            })}
            {students.data?.total === 0 && <p className="py-2 text-muted">No matching students.</p>}
          </div>
          {!!students.data && students.data.total > students.data.items.length && <p className="text-sm text-muted">Search for students who are outside the current results.</p>}
        </section>
      </div>
      <ApiErrorBox error={save.error} />
      <div className="flex items-center gap-3">
        <button className="btn-primary" type="submit" disabled={save.isPending || !title.trim()}>{save.isPending ? "Saving…" : "Save draft"}</button>
        <span className="text-sm text-muted">Students gain access when you publish.</span>
      </div>
    </form>
  );
}
