import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

/** Empty list placeholder that says what is missing and what to do next. */
export default function EmptyState({
  icon: Icon,
  title,
  children,
}: {
  icon?: LucideIcon;
  title: string;
  children?: ReactNode;
}) {
  return (
    <div className="empty-state">
      {Icon && <Icon size={22} aria-hidden="true" />}
      <p className="empty-state-title">{title}</p>
      {children && <p className="max-w-[48ch] text-sm">{children}</p>}
    </div>
  );
}

/** Placeholder rows shown while a list loads. Purely visual; the surrounding region announces loading. */
export function SkeletonRows({ rows = 3, className = "h-10" }: { rows?: number; className?: string }) {
  return (
    <div className="space-y-2" aria-hidden="true">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className={`skeleton ${className}`} />
      ))}
    </div>
  );
}
