export function remainingTtlSeconds(expiresAt?: string | null, nowMs = Date.now()): number | null {
  if (!expiresAt) return null;
  const target = Date.parse(expiresAt);
  if (Number.isNaN(target)) return null;
  return Math.floor((target - nowMs) / 1000);
}
