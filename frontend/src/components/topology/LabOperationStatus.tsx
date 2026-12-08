import { Check, Loader2 } from "lucide-react";
import type { SandboxOperation } from "../../api/types";
import ApiErrorBox from "../ApiErrorBox";

export default function LabOperationStatus({
  operation, tracking, error,
}: { operation?: SandboxOperation; tracking?: boolean; error?: unknown }) {
  return (
    <>
      {error ? (
        <ApiErrorBox error={error} />
      ) : (
        tracking && (
          <p role="status" className="flex items-center gap-1.5 text-sm text-muted">
            <Loader2 size={14} className="animate-spin" aria-hidden="true" /> Working…
          </p>
        )
      )}
      {operation?.status === "succeeded" && (
        <p role="status" className="flex items-center gap-1.5 text-sm text-ok">
          <Check size={14} aria-hidden="true" /> Done.
        </p>
      )}
      {operation?.status === "cancelled" && (
        <p role="status" className="text-sm text-muted">Cancelled.</p>
      )}
      {operation?.status === "failed" && (
        <p role="alert" className="text-sm text-bad">{operation.error_message ?? "Operation failed."}</p>
      )}
    </>
  );
}
