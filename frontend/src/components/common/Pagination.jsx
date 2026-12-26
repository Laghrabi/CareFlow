import { useState } from "react";
import "../../styles/Pagination.css";

const pageSize = 10;

export default function Pagination({ items, children }) {
  const [page, setPage] = useState(1);
  const totalPages = Math.max(1, Math.ceil(items.length / pageSize));

  // A refresh can remove the last page.
  if (page > totalPages) {
    setPage(totalPages);
    return null;
  }

  if (!items.length) return null;

  const start = (page - 1) * pageSize;
  const end = Math.min(start + pageSize, items.length);
  const first = Math.max(1, page - 2);
  const last = Math.min(totalPages, page + 2);
  const pages = [];
  for (let number = first; number <= last; number++) {
    pages.push(number);
  }

  return (
    <>
      {children(items.slice(start, end))}
      <nav className="cf-pagination" aria-label="Pagination">
        <span role="status">{start + 1}–{end} of {items.length} results</span>
        <button type="button" className="cf-small-button" disabled={page === 1}
          onClick={() => setPage(page - 1)}>Previous</button>
        {pages.map((number) => (
          <button key={number} type="button" className="cf-small-button"
            aria-label={`Page ${number}`} aria-current={number === page ? "page" : undefined}
            onClick={() => setPage(number)}>{number}</button>
        ))}
        <button type="button" className="cf-small-button" disabled={page === totalPages}
          onClick={() => setPage(page + 1)}>Next</button>
      </nav>
    </>
  );
}
