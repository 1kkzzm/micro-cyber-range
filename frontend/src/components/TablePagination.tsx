type Props = {
  data?: { total: number; limit: number; items: readonly unknown[] };
  offset: number;
  onChange: (offset: number) => void;
  pending: boolean;
};

export default function TablePagination({ data, offset, onChange, pending }: Props) {
  if (offset === 0 && !pending && (!data || data.total <= data.limit)) return null;

  const limit = data?.limit ?? offset;
  const lastOffset = data ? Math.max(0, Math.ceil(data.total / data.limit) - 1) * data.limit : 0;
  const previous = Math.min(Math.max(0, offset - limit), lastOffset);
  const canGoBack = offset > 0 && !pending;
  const canGoForward = Boolean(data && offset < lastOffset && !pending);

  return (
    <nav aria-label="Phân trang danh sách" className="flex flex-wrap items-center justify-between gap-3">
      <p role="status" className="text-sm text-slate-300">
        {pending ? "Đang tải danh sách…" : data && (data.items.length
          ? `${offset + 1}–${offset + data.items.length} / ${data.total}`
          : "Trang này đã hết mục.")}
      </p>
      <div className="ml-auto flex flex-wrap gap-2">
        <button type="button" className="btn-ghost min-h-11 aria-disabled:opacity-50"
          aria-disabled={!canGoBack} onClick={() => { if (canGoBack) onChange(previous); }}>
          {!data && offset > 0 && !pending ? "Trang đầu" : "Trang trước"}
        </button>
        <button type="button" className="btn-ghost min-h-11 aria-disabled:opacity-50"
          aria-disabled={!canGoForward} onClick={() => { if (canGoForward) onChange(offset + limit); }}>
          Trang sau
        </button>
      </div>
    </nav>
  );
}
