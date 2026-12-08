import { AlertTriangle, CircleAlert } from "lucide-react";
import { ApiError, formatApiDetail } from "../api/client";

/** Hiển thị lỗi API; 501 = endpoint backend còn TODO (giúp team biết đang chờ ai). */
export default function ApiErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  const isTodo = error instanceof ApiError && error.status === 501;
  const Icon = isTodo ? AlertTriangle : CircleAlert;
  const items = error instanceof ApiError ? formatApiDetail(error.detail) : null;
  return (
    <div role="alert" className={isTodo ? "notice notice-warn" : "notice notice-bad"}>
      <Icon size={16} aria-hidden="true" />
      <div className="min-w-0 break-words">
        {items && items.length > 1 ? (
          <>
            <span>{isTodo ? "Not implemented in the backend yet:" : "Error:"}</span>
            <ul className="mt-1 list-disc space-y-0.5 pl-4">
              {items.map((item, idx) => (
                <li key={`${idx}-${item}`}>{item}</li>
              ))}
            </ul>
          </>
        ) : (
          <span>
            {isTodo ? "Not implemented in the backend yet: " : "Error: "}
            {items ? items[0] : error instanceof Error ? error.message : String(error)}
          </span>
        )}
      </div>
    </div>
  );
}
