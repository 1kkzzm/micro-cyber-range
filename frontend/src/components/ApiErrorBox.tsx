import { AlertTriangle, CircleAlert } from "lucide-react";
import { ApiError } from "../api/client";

/** Hiển thị lỗi API; 501 = endpoint backend còn TODO (giúp team biết đang chờ ai). */
export default function ApiErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const isTodo = error instanceof ApiError && error.status === 501;
  const Icon = isTodo ? AlertTriangle : CircleAlert;
  return (
    <div role="alert" className={isTodo ? "notice notice-warn" : "notice notice-bad"}>
      <Icon size={16} aria-hidden="true" />
      <span className="min-w-0 break-words">
        {isTodo ? "Not implemented in the backend yet: " : "Error: "}
        {error instanceof Error ? error.message : String(error)}
      </span>
    </div>
  );
}
