import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router";
import { LAB_CATEGORIES, type LabCategory } from "../../lib/labCategories";

export default function LabCategories({ base, active }: { base: string; active?: LabCategory | "all" }) {
  return (
    <nav className="space-y-3" aria-label="Lab categories">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">Lab categories</h2>
        <Link className="btn-ghost btn-sm" to={base} aria-current={active === "all" ? "page" : undefined}>All labs</Link>
      </div>
      <div className="grid gap-3 md:grid-cols-3">
        {Object.entries(LAB_CATEGORIES).map(([key, item]) => (
          <Link key={key} className="academy-track flex-nowrap hover:border-line-strong"
            data-mode={key} aria-current={active === key ? "page" : undefined}
            to={`${base}?category=${key}`}>
            <item.icon size={21} className="flex-none" aria-hidden="true" />
            <span className="min-w-0 flex-1">
              <span className="block font-semibold">{item.label}</span>
              <span className="block text-sm text-muted">{item.caption}</span>
            </span>
            <ArrowUpRight size={14} className="flex-none opacity-70" aria-hidden="true" />
          </Link>
        ))}
      </div>
    </nav>
  );
}
