import { yaml } from "@codemirror/lang-yaml";
import CodeMirror from "@uiw/react-codemirror";
import { CheckCircle2, Eye, Save, XCircle } from "lucide-react";
import { useState } from "react";
import { api } from "../../api/client";
import { usePreviewYaml, useValidateYaml } from "../../api/hooks";
import ApiErrorBox from "../../components/ApiErrorBox";
import TopologyGraph from "../../components/topology/TopologyGraph";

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

/**
 * Editor YAML cho instructor: Validate + Preview graph đã chạy được với backend hiện tại
 * (POST /scenarios/validate, /scenarios/preview). Lưu (POST /scenarios) chờ LAB Step 4.
 */
export default function ScenarioEditorPage() {
  const [text, setText] = useState(TEMPLATE);
  const validate = useValidateYaml();
  const preview = usePreviewYaml();
  const [saveErr, setSaveErr] = useState<unknown>(null);

  const save = async () => {
    setSaveErr(null);
    try {
      await api("/scenarios", { method: "POST", body: { topology_yaml: text, is_published: false } });
    } catch (e) {
      setSaveErr(e);
    }
  };

  return (
    <div className="grid h-full grid-cols-2 gap-4">
      <div className="flex min-h-0 flex-col gap-2">
        <div className="flex gap-2">
          <button className="btn-ghost" onClick={() => validate.mutate(text)}>
            <CheckCircle2 size={14} /> Validate
          </button>
          <button className="btn-ghost" onClick={() => preview.mutate(text)}>
            <Eye size={14} /> Preview
          </button>
          <button className="btn-primary" onClick={save}>
            <Save size={14} /> Lưu
          </button>
        </div>
        <CodeMirror value={text} onChange={setText} extensions={[yaml()]} theme="dark"
          height="calc(100vh - 140px)" className="overflow-hidden rounded-md text-sm" />
      </div>

      <div className="space-y-3 overflow-auto">
        {validate.data &&
          (validate.data.valid ? (
            <div className="flex items-center gap-2 text-green-400">
              <CheckCircle2 size={16} /> Hợp lệ — {validate.data.node_count} node,{" "}
              {validate.data.network_count} network
            </div>
          ) : (
            <ul className="space-y-1 text-sm text-rose-300">
              {validate.data.errors?.map((e) => (
                <li key={e} className="flex gap-2"><XCircle size={14} className="mt-0.5" /> {e}</li>
              ))}
            </ul>
          ))}
        <ApiErrorBox error={validate.error ?? preview.error ?? saveErr} />
        {preview.data && <TopologyGraph graph={preview.data} height={600} />}
      </div>
    </div>
  );
}
