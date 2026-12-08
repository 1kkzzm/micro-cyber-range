import { FileDown, Network, Radio, ShieldCheck, SquareTerminal } from "lucide-react";
import type { components } from "../api/schema";
import type { LearningTopic } from "../api/types";

export type PracticeMode = components["schemas"]["LearningLab"]["mode"];

export const SCENARIO_MODES = {
  files: { label: "Files", icon: FileDown },
  instance: { label: "Instance", icon: Radio },
  network: { label: "Networking", icon: Network },
  defense: { label: "Defense", icon: ShieldCheck },
  workspace: { label: "Linux workspace", icon: SquareTerminal },
} satisfies Record<PracticeMode, { label: string; icon: typeof FileDown }>;

export function groupLearningScenarios(path: LearningTopic[] = []) {
  const topics = new Map<string, { key: string; label: string; labs: LearningTopic["labs"] }>();
  for (const { title, labs } of path) {
    if (!labs.length) continue;
    const label = title.trim() || "General";
    const key = label.toLowerCase();
    const topic = topics.get(key);
    if (topic) topic.labs.push(...labs);
    else topics.set(key, { key, label, labs: [...labs] });
  }
  return [...topics.values()];
}
