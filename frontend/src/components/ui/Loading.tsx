import { Loader2 } from "lucide-react";

/** Full-area loading message used while a route chunk or the session is being restored. */
export default function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 p-8 text-muted">
      <Loader2 size={16} className="animate-spin text-subtle" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}
