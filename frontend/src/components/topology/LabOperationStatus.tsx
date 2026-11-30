import type { SandboxOperation } from "../../api/types";
import ApiErrorBox from "../ApiErrorBox";

export default function LabOperationStatus({
  operation, tracking, error,
}: { operation?: SandboxOperation; tracking?: boolean; error?: unknown }) {
  return (
    <>
      {error ? <ApiErrorBox error={error} /> : tracking && <p role="status">Working…</p>}
      {operation?.status === "succeeded" && <p role="status">Done.</p>}
      {operation?.status === "cancelled" && <p role="status">Cancelled.</p>}
      {operation?.status === "failed" && (
        <p role="alert" className="text-rose-300">{operation.error_message ?? "Operation failed."}</p>
      )}
    </>
  );
}
