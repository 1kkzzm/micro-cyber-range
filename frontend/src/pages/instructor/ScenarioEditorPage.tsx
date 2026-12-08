import { useMutation, useQueryClient } from "@tanstack/react-query";
import { yaml } from "@codemirror/lang-yaml";
import CodeMirror, { EditorView } from "@uiw/react-codemirror";
import { CheckCircle2, Eye, Save, XCircle } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { isMap, parseDocument } from "yaml";
import { api } from "../../api/client";
import { qk, usePreviewYaml, useScenario, useValidateYaml } from "../../api/hooks";
import type { Scenario } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import TopologyGraph from "../../components/topology/TopologyGraph";
import ConfirmDialog from "../../components/ui/ConfirmDialog";
import EmptyState from "../../components/ui/EmptyState";
import Loading from "../../components/ui/Loading";
import PageHeader from "../../components/ui/PageHeader";
import AddChallengeForm from "./AddChallengeForm";

const YAML_EXTENSIONS = [yaml(), EditorView.lineWrapping];

const TEMPLATE = `apiVersion: cyberrange.io/v1
kind: Lab
metadata:
  name: my-first-lab
  title: "First lab"
networks:
  - { name: lan1, subnet: 10.0.1.0/24 }
nodes:
  - name: h1
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.0.1.10/24 }
  - name: h2
    kind: host
    image: cyberrange/host:latest
    interfaces:
      - { name: eth1, network: lan1, ip: 10.0.1.20/24 }
`;

export default function ScenarioEditorPage() {
  const { scenarioId } = useParams();
  const query = useScenario(scenarioId);
  if (scenarioId && !query.data) {
    return query.isPending ? <Loading label="Loading YAML…" /> : <ApiErrorBox error={query.error} />;
  }
  return <Editor key={scenarioId ?? "new"} revision={query.data} />;
}

function Editor({ revision }: { revision?: { scenario: Scenario; etag: string } }) {
  const [base, setBase] = useState(revision);
  const [text, setText] = useState(base?.scenario.topology_yaml ?? TEMPLATE);
  const [topic, setTopic] = useState(revision?.scenario.learning_topic ?? "");
  const [order, setOrder] = useState(revision?.scenario.learning_order ?? 0);
  const [adding, setAdding] = useState(false);
  const [confirmReload, setConfirmReload] = useState(false);
  const dirty = Boolean(
    base &&
      (text !== base.scenario.topology_yaml ||
        topic !== (base.scenario.learning_topic ?? "") ||
        order !== (base.scenario.learning_order ?? 0)),
  );
  const navigate = useNavigate();
  const queries = useQueryClient();
  const validate = useValidateYaml();
  const preview = usePreviewYaml();
  const validation = validate.variables === text ? validate.data : undefined;
  const graph = preview.variables === text ? preview.data : undefined;
  const save = useMutation({
    mutationFn: (copy: boolean) => {
      const body = { topology_yaml: text, learning_topic: topic.trim(), learning_order: order };
      if (!base) return api<Scenario>("/scenarios", { method: "POST", body });
      if (!copy) return api<Scenario>(`/scenarios/${base.scenario.id}`, { method: "PATCH", body, ifMatch: base.etag });
      const topology = parseDocument(text);
      if (topology.errors.length || !isMap(topology.get("metadata", true))) {
        throw new Error("Fix the topology YAML before saving a draft copy.");
      }
      const suffix = Array.from(crypto.getRandomValues(new Uint32Array(2)), (value) => value.toString(16).padStart(8, "0")).join("");
      const slug = base.scenario.slug.slice(0, 46).replace(/-+$/, "");
      topology.setIn(["metadata", "name"], `${slug}-${suffix}`);
      return api<Scenario>(`/scenarios/${base.scenario.id}/draft-copy`, {
        method: "POST", body: { ...body, topology_yaml: topology.toString() }, ifMatch: base.etag,
      });
    },
    onError: () => { void queries.invalidateQueries({ queryKey: qk.scenarios }); },
    onSuccess: (scenario, copy) => {
      void queries.invalidateQueries({ queryKey: qk.scenarios });
      void queries.invalidateQueries({ queryKey: qk.learning });
      void navigate(copy ? `/instructor/scenarios/${scenario.id}` : "/instructor/scenarios");
    },
  });


  return (
    <div className="space-y-4">
      <PageHeader
        title={base ? "Edit scenario" : "New scenario"}
        description={base ? base.scenario.title : "Describe the lab topology in YAML. Validate and preview before saving."}
        actions={
          <>
            {dirty && <span className="badge badge-warn">Unsaved changes</span>}
            <button className="btn-ghost" disabled={validate.isPending} onClick={() => validate.mutate(text)}>
              <CheckCircle2 size={14} aria-hidden="true" /> {validate.isPending ? "Validating…" : "Validate"}
            </button>
            <button className="btn-ghost" disabled={preview.isPending} onClick={() => preview.mutate(text)}>
              <Eye size={14} aria-hidden="true" /> {preview.isPending ? "Previewing…" : "Preview"}
            </button>
            <button className="btn-ghost" disabled={adding || save.isPending} onClick={() => setAdding(true)}>
              Add challenge
            </button>
            {base && revision && base.etag !== revision.etag && (
              <button className="btn-ghost" disabled={save.isPending || adding} onClick={() => setConfirmReload(true)}>Load latest</button>
            )}
            {base && <button className="btn-ghost" disabled={save.isPending || adding} onClick={() => save.mutate(true)}>Save as new draft</button>}
            <button className="btn-primary" disabled={save.isPending || adding} onClick={() => save.mutate(false)}>
              <Save size={14} aria-hidden="true" /> {save.isPending ? "Saving…" : "Save"}
            </button>
          </>
        }
      />
      <div className="card grid gap-3 sm:grid-cols-2">
        <label className="field"><span className="field-label">Learning topic</span>
          <input className="input" value={topic} maxLength={80} disabled={save.isPending}
            placeholder="Use the first topology tag" onChange={(event) => setTopic(event.target.value)} />
        </label>
        <label className="field"><span className="field-label">Order within topic</span>
          <input className="input" type="number" min={0} max={10000} value={order} disabled={save.isPending}
            onChange={(event) => setOrder(event.target.valueAsNumber || 0)} />
        </label>
      </div>
      {adding && <AddChallengeForm text={text} add={setText} close={() => setAdding(false)} disabled={save.isPending} />}
      <div className="grid gap-4 lg:grid-cols-2">
        <div className="min-w-0 overflow-hidden rounded-panel border border-line">
          <CodeMirror value={text} onChange={setText} editable={!save.isPending} readOnly={save.isPending}
            extensions={YAML_EXTENSIONS} theme="dark"
            height="calc(100dvh - 210px)" minHeight="420px" className="text-sm" aria-label="Scenario YAML" />
        </div>

        <div className="min-w-0 space-y-3">
          {validation &&
            (validation.valid ? (
              <div className="notice notice-ok">
                <CheckCircle2 size={16} aria-hidden="true" />
                <span>Valid — {validation.node_count} node,{" "}
                {validation.network_count} network</span>
              </div>
            ) : (
              <ul className="notice notice-bad flex-col">
                {validation.errors?.map((e) => (
                  <li key={e} className="flex gap-2 text-sm"><XCircle size={14} className="mt-0.5 flex-none" aria-hidden="true" /> {e}</li>
                ))}
              </ul>
            ))}
          {validation?.warnings?.map((warning) => (
            <p className="notice notice-warn" key={warning}>{warning}</p>
          ))}
          <ApiErrorBox error={save.error ?? (validate.variables === text ? validate.error : null)
            ?? (preview.variables === text ? preview.error : null)} />
          {graph ? (
            <TopologyGraph graph={graph} height={600} />
          ) : (
            <div className="card">
              <EmptyState icon={Eye} title="No preview yet">
                Select Preview to draw the topology described by your YAML.
              </EmptyState>
            </div>
          )}
        </div>
      </div>
      <ConfirmDialog
        open={confirmReload}
        title="Load latest scenario revision?"
        description="Load the latest saved version and discard your current unsaved draft?"
        confirmLabel="Load latest"
        tone="danger"
        onCancel={() => setConfirmReload(false)}
        onConfirm={() => {
          setConfirmReload(false);
          if (revision) {
            setBase(revision);
            setText(revision.scenario.topology_yaml);
            setTopic(revision.scenario.learning_topic ?? "");
            setOrder(revision.scenario.learning_order ?? 0);
            save.reset();
          }
        }}
      />
    </div>
  );
}
