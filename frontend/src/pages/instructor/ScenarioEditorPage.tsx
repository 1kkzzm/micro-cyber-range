import { useMutation, useQueryClient } from "@tanstack/react-query";
import { yaml } from "@codemirror/lang-yaml";
import CodeMirror from "@uiw/react-codemirror";
import { CheckCircle2, Eye, Save, XCircle } from "lucide-react";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api } from "../../api/client";
import { qk, usePreviewYaml, useScenario, useValidateYaml } from "../../api/hooks";
import type { Scenario } from "../../api/types";
import ApiErrorBox from "../../components/ApiErrorBox";
import TopologyGraph from "../../components/topology/TopologyGraph";

const YAML_EXTENSIONS = [yaml()];

const TEMPLATE = `apiVersion: cyberrange.io/v1
kind: Lab
metadata:
  name: my-first-lab
  title: "Lab đầu tiên"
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
    return query.isPending ? <p>Đang tải YAML…</p> : <ApiErrorBox error={query.error} />;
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
    <div className="grid h-full gap-4 lg:grid-cols-2">
      <div className="flex min-h-0 flex-col gap-2">
        <div className="flex flex-wrap gap-2">
          <button className="btn-ghost" disabled={validate.isPending} onClick={() => validate.mutate(text)}>
            <CheckCircle2 size={14} /> {validate.isPending ? "Đang kiểm tra…" : "Kiểm tra YAML"}
          </button>
          <button className="btn-ghost" disabled={preview.isPending} onClick={() => preview.mutate(text)}>
            <Eye size={14} /> {preview.isPending ? "Đang dựng sơ đồ…" : "Xem sơ đồ"}
          </button>
          {base && revision && base.etag !== revision.etag && (
            <button className="btn-ghost" disabled={save.isPending} onClick={() => {
              if (window.confirm("Tải phiên bản mới và bỏ bản nháp hiện tại?")) {
                setBase(revision);
                setText(revision.scenario.topology_yaml);
                save.reset();
              }
            }}>Tải bản mới</button>
          )}
          <button className="btn-primary" disabled={save.isPending} onClick={() => save.mutate()}>
            <Save size={14} /> {save.isPending ? "Đang lưu…" : "Lưu"}
          </button>
        </div>
        <CodeMirror value={text} onChange={setText} editable={!save.isPending} readOnly={save.isPending}
          extensions={YAML_EXTENSIONS} theme="dark"
          height="calc(100vh - 140px)" className="overflow-hidden rounded-md text-sm" />
      </div>

      <div className="space-y-3 overflow-auto">
        {validation &&
          (validation.valid ? (
            <div className="flex items-center gap-2 text-green-400">
              <CheckCircle2 size={16} /> Hợp lệ — {validation.node_count} node,{" "}
              {validation.network_count} network
            </div>
          ) : (
            <ul className="space-y-1 text-sm text-rose-300">
              {validation.errors?.map((e) => (
                <li key={e} className="flex gap-2"><XCircle size={14} className="mt-0.5" /> {e}</li>
              ))}
            </ul>
          ))}
        {validation?.warnings?.map((warning) => <p className="text-amber-300" key={warning}>{warning}</p>)}
        <ApiErrorBox error={save.error ?? (validate.variables === text ? validate.error : null) ??
          (preview.variables === text ? preview.error : null)} />
        {graph && <TopologyGraph graph={graph} height={600} />}
      </div>
    </div>
  );
}
