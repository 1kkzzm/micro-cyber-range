import { useMutation, useQueryClient } from "@tanstack/react-query";
import { yaml } from "@codemirror/lang-yaml";
import CodeMirror, { EditorView } from "@uiw/react-codemirror";
import { CheckCircle2, Eye, Save, XCircle } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api } from "../../api/client";
import { qk, usePreviewYaml, useScenario, useValidateYaml } from "../../api/hooks";
import type { Scenario } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import TopologyGraph from "../../components/topology/TopologyGraph";
import EmptyState from "../../components/ui/EmptyState";
import Loading from "../../components/ui/Loading";
import PageHeader from "../../components/ui/PageHeader";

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
  const navigate = useNavigate();
  const queries = useQueryClient();
  const validate = useValidateYaml();
  const preview = usePreviewYaml();
  const validation = validate.variables === text ? validate.data : undefined;
  const graph = preview.variables === text ? preview.data : undefined;
  const save = useMutation({
    mutationFn: () => base
      ? api(`/scenarios/${base.scenario.id}`, {
          method: "PATCH", body: { topology_yaml: text }, ifMatch: base.etag,
        })
      : api("/scenarios", { method: "POST", body: { topology_yaml: text } }),
    onError: () => { void queries.invalidateQueries({ queryKey: qk.scenarios }); },
    onSuccess: () => {
      void queries.invalidateQueries({ queryKey: qk.scenarios });
      void navigate("/instructor/scenarios");
    },
  });


  return (
    <div className="space-y-4">
      <PageHeader
        title={base ? "Edit scenario" : "New scenario"}
        description={base ? base.scenario.title : "Describe the lab topology in YAML. Validate and preview before saving."}
        actions={
          <>
            <button className="btn-ghost" disabled={validate.isPending} onClick={() => validate.mutate(text)}>
              <CheckCircle2 size={14} aria-hidden="true" /> {validate.isPending ? "Validating…" : "Validate"}
            </button>
            <button className="btn-ghost" disabled={preview.isPending} onClick={() => preview.mutate(text)}>
              <Eye size={14} aria-hidden="true" /> {preview.isPending ? "Previewing…" : "Preview"}
            </button>
            {base && revision && base.etag !== revision.etag && (
              <button className="btn-ghost" disabled={save.isPending} onClick={() => {
                if (window.confirm("Load the latest version and discard the current draft?")) {
                  setBase(revision);
                  setText(revision.scenario.topology_yaml);
                  save.reset();
                }
              }}>Load latest</button>
            )}
            <button className="btn-primary" disabled={save.isPending} onClick={() => save.mutate()}>
              <Save size={14} aria-hidden="true" /> {save.isPending ? "Saving…" : "Save"}
            </button>
          </>
        }
      />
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
    </div>
  );
}
