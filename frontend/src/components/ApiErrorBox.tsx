import { ApiError } from "../api/client";

/** Hiển thị lỗi API; 501 = endpoint backend còn TODO (giúp team biết đang chờ ai). */
export default function ApiErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const isTodo = error instanceof ApiError && error.status === 501;
  return (
    <div
      className={
        isTodo
          ? "rounded-md border border-amber-700 bg-amber-950/40 p-3 text-sm text-amber-300"
          : "rounded-md border border-rose-700 bg-rose-950/40 p-3 text-sm text-rose-300"
      }
    >
      {isTodo ? "Not implemented in the backend yet: " : "Error: "}
      {error instanceof Error ? error.message : String(error)}
    </div>
  );
}
