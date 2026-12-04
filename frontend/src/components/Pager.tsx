// Previous / Next for a paginated report table. Hidden when everything fits on one page.
export function Pager({ page, total, pageSize, onPage }: { page: number; total: number; pageSize: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  if (pages <= 1) return null;
  return (
    <div className="pager">
      <button className="btn compact" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      <span>Page {page} of {pages} · {total} rows</span>
      <button className="btn compact" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </div>
  );
}
