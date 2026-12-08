import { Compass } from "lucide-react";
import { Link } from "react-router";

export default function NotFoundPage() {
  return (
    <div className="mx-auto mt-10 w-full max-w-lg">
      <div className="card space-y-4">
        <div className="flex items-center gap-3">
          <span className="rounded-control border border-line-strong bg-raised p-2 text-accent">
            <Compass size={18} aria-hidden="true" />
          </span>
          <div>
            <p className="font-mono text-xs uppercase tracking-wider text-subtle">404</p>
            <h1 className="text-lg font-semibold">Page not found</h1>
          </div>
        </div>
        <p className="text-sm text-muted">
          The page or lab route you requested does not exist or has moved.
        </p>
        <Link className="btn-primary" to="/">
          Back to dashboard
        </Link>
      </div>
    </div>
  );
}
