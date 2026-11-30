/** Product mark: three linked nodes (two defenders and one attacker) on a dark tile. Same drawing as favicon.svg. */
export default function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="flex-none">
      <rect width="32" height="32" rx="7" fill="oklch(0.255 0.016 255)" />
      <path
        d="M9 10L23 10L16 23Z"
        fill="none"
        stroke="oklch(0.66 0.014 255)"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      <circle cx="9" cy="10" r="3" fill="oklch(0.76 0.12 240)" />
      <circle cx="23" cy="10" r="3" fill="oklch(0.76 0.12 240)" />
      <circle cx="16" cy="23" r="3" fill="oklch(0.74 0.15 20)" />
    </svg>
  );
}
