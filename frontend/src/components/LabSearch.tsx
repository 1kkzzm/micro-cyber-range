import { Search } from "lucide-react";
import type { useLabSearch } from "../lib/useLabSearch";

export default function LabSearch({ filter }: { filter: ReturnType<typeof useLabSearch> }) {
  return (
    <label className="relative block w-full sm:w-64">
      <Search
        size={16}
        className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-subtle"
        aria-hidden="true"
      />
      <input
        type="search"
        autoComplete="off"
        aria-label="Search labs"
        maxLength={200}
        placeholder="Search by name or slug"
        className="input pl-9"
        value={filter.value}
        onChange={(e) => filter.setValue(e.target.value)}
      />
    </label>
  );
}
