import { useState, type FormEvent } from "react";
import { isMap, isSeq, parseDocument, Scalar, visit } from "yaml";
import ApiErrorBox from "../../components/ApiErrorBox";

export default function AddChallengeForm({ text, add, close, disabled }: {
  text: string;
  add: (next: string) => void;
  close: () => void;
  disabled: boolean;
}) {
  const [kind, setKind] = useState<"flag" | "check">("flag");
  const [error, setError] = useState<unknown>(null);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const fields = new FormData(event.currentTarget);
    const get = (name: string) => String(fields.get(name) ?? "").trim();
    try {
      const topology = parseDocument(text);
      if (topology.errors.length || !isMap(topology.contents)) {
        throw new Error("Fix the topology YAML before adding a challenge.");
      }
      const rule = parseDocument(get("rule"));
      if (rule.errors.length || !isMap(rule.contents)) {
        throw new Error("Enter the flag or check configuration as a YAML mapping.");
      }
      const key = get("key");
      const title = get("title");
      if (!/^[a-z][a-z0-9-]{0,19}$/.test(key) || !title) {
        throw new Error("Enter a title and a key of up to 20 lowercase letters, numbers or hyphens, starting with a letter.");
      }
      const challenges = topology.get("challenges", true);
      if (challenges !== undefined && !isSeq(challenges)) {
        throw new Error("The challenges field must be a YAML list.");
      }
      if (isSeq(challenges) && challenges.items.some((item) => isMap(item) && item.get("key") === key)) {
        throw new Error("A challenge already uses this key.");
      }
      const challenge = {
        key, title,
        description: get("description"),
        points: Number(get("points")),
        type: kind,
        [kind]: rule.toJS(),
        ...(get("category") && { category: get("category") }),
        ...(get("difficulty") && { difficulty: get("difficulty") }),
        ...(get("rating") && { rating: Number(get("rating")) }),
      };
      const node = topology.createNode(challenge);
      // PyYAML also resolves YAML 1.1 scalars such as on, no and dates.
      visit(node, { Scalar(key, scalar) {
        if (key !== "key" && typeof scalar.value === "string") scalar.type = Scalar.QUOTE_DOUBLE;
      } });
      if (challenges === undefined) topology.set("challenges", topology.createNode([]));
      topology.addIn(["challenges"], node);
      add(topology.toString());
      close();
    } catch (err) {
      setError(err);
    }
  }

  return (
    <form className="card space-y-4" aria-label="Add challenge" onSubmit={submit}>
      <h2 className="panel-title">Add challenge</h2>
      <p className="text-sm text-muted">Add the challenge to the draft or cancel to unlock scenario saving.</p>
      <ApiErrorBox error={error} />
      <fieldset className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" disabled={disabled}>
        <label className="field"><span className="field-label">Key</span>
          <input name="key" className="input font-mono" required maxLength={20} placeholder="e.g. sqli-flag" />
        </label>
        <label className="field"><span className="field-label">Title</span>
          <input name="title" className="input" required maxLength={200} />
        </label>
        <label className="field"><span className="field-label">Points</span>
          <input name="points" className="input" type="number" min="0" max="1000" defaultValue="10" required />
        </label>
        <label className="field"><span className="field-label">Category</span>
          <input name="category" className="input" maxLength={80} placeholder="Use the learning topic" />
        </label>
        <label className="field"><span className="field-label">Difficulty</span>
          <select name="difficulty" className="input" defaultValue="">
            <option value="">Use the lab difficulty</option><option value="easy">Easy</option>
            <option value="medium">Medium</option><option value="hard">Hard</option>
          </select>
        </label>
        <label className="field"><span className="field-label">Rating (1–5)</span>
          <input name="rating" className="input" type="number" min="1" max="5" />
        </label>
        <label className="field"><span className="field-label">Type</span>
          <select className="input" value={kind} onChange={(event) => setKind(event.target.value === "check" ? "check" : "flag")}>
            <option value="flag">Flag</option><option value="check">Automatic check</option>
          </select>
        </label>
        <label className="field sm:col-span-2"><span className="field-label">Description</span>
          <textarea name="description" className="input" rows={2} />
        </label>
        <label className="field sm:col-span-2 lg:col-span-3"><span className="field-label">{kind === "flag" ? "Flag" : "Check"} configuration (YAML)</span>
          <textarea key={kind} name="rule" className="input font-mono" required rows={4}
            placeholder={kind === "flag" ? "sha256: <64 hex characters>" : "kind: ping\nfrom: host1\ntarget: 10.0.1.20"} />
        </label>
      </fieldset>
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="btn-primary" disabled={disabled}>Add to draft</button>
        <button type="button" className="btn-ghost" onClick={close}>Cancel</button>
      </div>
    </form>
  );
}
