import type { components } from "../../api/schema";

export type Stats = components["schemas"]["SystemStats"];
export type Point = { cpu: number; mem: number };

export const HISTORY = 60; // 60 mẫu x 5 s = 5 phút
export const RAM_BUDGET_MB = 2560; // spec: RAM idle < 2.5 GB

/** RAM Cyber Range đang dùng (MB); null khi worker chưa gửi snapshot. */
export function appMemMb(stats: Stats): number | null {
  if (stats.app_mem_platform_mb == null || stats.app_mem_sandboxes_mb == null) return null;
  return stats.app_mem_platform_mb + stats.app_mem_sandboxes_mb;
}

/**
 * Nối 1 điểm vào lịch sử (giữ HISTORY điểm). Chưa có snapshot RAM thì giữ giá trị trước đó thay vì
 * vẽ 0% giả — thẻ RAM vẫn hiện "—" và cảnh báo worker.
 */
export function appendPoint(prev: Point[], stats: Stats): Point[] {
  const appMem = appMemMb(stats);
  const mem = appMem == null ? (prev.at(-1)?.mem ?? 0) : (100 * appMem) / RAM_BUDGET_MB;
  return [...prev.slice(-(HISTORY - 1)), { cpu: stats.cpu_percent, mem }];
}
