type Props = {
  data?: { total: number; limit: number; items: readonly unknown[] };
  offset: number;
  onChange: (offset: number) => void;
  pending: boolean;
  label?: string;
};

export default function TablePagination({
  data,
  offset,
  onChange,
  pending,
  label = "Table pagination",
}: Props) {
  if (offset === 0 && !pending && (!data || data.total <= data.limit)) return null;

  const limit = Math.max(1, data?.limit ?? (offset || 1));
  const lastOffset = data ? Math.max(0, Math.ceil(data.total / limit) - 1) * limit : 0;
  const previous = Math.min(Math.max(0, offset - limit), lastOffset);
  const canGoBack = offset > 0 && !pending;
  const canGoForward = Boolean(data && offset < lastOffset && !pending);

  return (
    <nav className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-3" aria-label={label}>
      <p role="status" className="text-sm text-muted">
        {pending
          ? "Loading…"
          : data && (data.items.length
            ? `${offset + 1}–${offset + data.items.length} of ${data.total}`
            : "No items on this page.")}
      </p>
      <div className="ml-auto flex gap-2">
        <button
          type="button"
          className="btn-ghost btn-sm"
          disabled={!canGoBack}
          onClick={() => { if (canGoBack) onChange(previous); }}
        >
          {!data && offset > 0 && !pending ? "First page" : "Previous"}
        </button>
        <button
          type="button"
          className="btn-ghost btn-sm"
          disabled={!canGoForward}
          onClick={() => { if (canGoForward) onChange(offset + limit); }}
        >
          Next
        </button>
      </div>
    </nav>
  );
}
