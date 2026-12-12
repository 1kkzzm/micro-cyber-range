import { useEffect, useState } from "react";

export function useLabSearch() {
  const [value, setValue] = useState("");
  const [query, setQuery] = useState("");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const trimmed = value.trim();
    if (trimmed === query) return;
    const timer = window.setTimeout(() => {
      setQuery(trimmed);
      setOffset(0);
    }, trimmed ? 220 : 0);
    return () => window.clearTimeout(timer);
  }, [value, query]);

  return { value, setValue, query, offset, setOffset };
}
