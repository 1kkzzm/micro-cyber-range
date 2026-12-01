import { useEffect, useRef, useState } from "react";
import { apiBlob } from "../../api/client";
import type { TopologyGraph } from "../../api/types";
import ApiErrorBox from "../ApiErrorBox";

export default function VpnDownload({ sandboxId, availability }: {
  sandboxId: string;
  availability: NonNullable<TopologyGraph["vpn_config_status"]>;
}) {
  const request = useRef<AbortController | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>();
  useEffect(() => () => request.current?.abort(), []);

  async function download() {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setError(undefined);
    try {
      const file = await apiBlob(`/sandboxes/${sandboxId}/vpn-config`, controller.signal);
      if (controller.signal.aborted) return;
      if (file.type !== "application/octet-stream") {
        throw new Error("File cấu hình WireGuard không hợp lệ");
      }
      const url = URL.createObjectURL(file);
      const link = document.createElement("a");
      link.href = url;
      link.download = `lab-${sandboxId.slice(0, 8)}.conf`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (cause) {
      if (!controller.signal.aborted) setError(cause);
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <section className="card space-y-2">
      <h3 className="font-semibold">WireGuard</h3>
      <button type="button" className="btn-primary" disabled={pending || availability !== "ready"}
        onClick={() => void download()}>
        {pending ? "Đang tải…" : "Tải cấu hình .conf"}
      </button>
      {availability !== "ready" && <p role="status" className="text-sm text-slate-400">
        {availability === "pending" ? "Đang chuẩn bị WireGuard…" : "WireGuard chưa khả dụng"}
      </p>}
      <ApiErrorBox error={error} />
    </section>
  );
}
