import { Flag, Network, ShieldCheck } from "lucide-react";
import { useSearchParams } from "react-router";

export const LAB_CATEGORIES = {
  ctf: { label: "CTF Practice", icon: Flag, caption: "Analyze files and solve challenges." },
  network: { label: "Network Labs", icon: Network, caption: "Configure routing and verify connectivity." },
  defense: { label: "Defense Exercises", icon: ShieldCheck, caption: "Investigate alerts and restore services." },
} as const;

export type LabCategory = keyof typeof LAB_CATEGORIES;

export function useLabCategoryFilter() {
  const [search, setSearch] = useSearchParams();
  const value = search.get("category");
  const category = value && Object.hasOwn(LAB_CATEGORIES, value) ? value as LabCategory : undefined;
  const requestedOffset = Number(search.get("offset") ?? 0);
  const offset = Number.isSafeInteger(requestedOffset) && requestedOffset > 0 ? requestedOffset : 0;
  const setOffset = (next: number) => {
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    if (search.get("archived") === "true") params.set("archived", "true");
    if (next) params.set("offset", String(next));
    setSearch(params);
  };
  return { category, offset, setOffset };
}
