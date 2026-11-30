import type { SandboxOperation } from "../../api/types";
import ApiErrorBox from "../ApiErrorBox";

export default function LabOperationStatus({
  operation, tracking, error,
}: { operation?: SandboxOperation; tracking?: boolean; error?: unknown }) {
  return (
    <>
      {error ? <ApiErrorBox error={error} /> : tracking && <p role="status">Đang xử lý…</p>}
      {operation?.status === "succeeded" && <p role="status">Đã hoàn tất.</p>}
      {operation?.status === "cancelled" && <p role="status">Đã hủy.</p>}
      {operation?.status === "failed" && (
        <p role="alert" className="text-rose-300">{operation.error_message ?? "Thao tác thất bại."}</p>
      )}
    </>
  );
}
