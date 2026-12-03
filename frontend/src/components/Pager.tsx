import { ChevronIcon, PageEdgeIcon } from "./Icons";
import { Select } from "./Select";

const PAGE_SIZES = [10, 25, 50, 100]; // the server accepts these (app/core/paging.py)

interface Props {
  page: number;
  pageCount: number;
  pageSize: number;
  setPage: (page: number) => void;
  setPageSize: (size: number) => void;
}

/** The page numbers to show: all of them up to 7, else the first, the last, and two either side
 *  of the current one, with gaps ("…") between. */
function pageNumbers(page: number, count: number): (number | "gap")[] {
  if (count <= 7) return Array.from({ length: count }, (_, i) => i + 1);
  const keep = new Set([1, count, page - 1, page, page + 1].filter((n) => n >= 1 && n <= count));
  if (page <= 3) [2, 3, 4].forEach((n) => keep.add(n));
  if (page >= count - 2) [count - 3, count - 2, count - 1].forEach((n) => keep.add(n));
  const sorted = [...keep].sort((a, b) => a - b);
  const out: (number | "gap")[] = [];
  sorted.forEach((n, i) => {
    if (i > 0 && n - sorted[i - 1] > 1) out.push("gap");
    out.push(n);
  });
  return out;
}

/** "Items per page" select plus first / previous / pages / next / last buttons. */
export function Pager({ page, pageCount, pageSize, setPage, setPageSize }: Props) {
  return (
    <div className="pager">
      <label className="pager__size">
        Items per page
        <Select compact value={pageSize} onChange={(e) => setPageSize(Number(e.target.value))}>
          {PAGE_SIZES.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </Select>
      </label>
      <nav className="pager__nav" aria-label="Pagination">
        <button type="button" aria-label="First page" disabled={page === 1} onClick={() => setPage(1)}>
          <PageEdgeIcon dir="first" />
        </button>
        <button type="button" aria-label="Previous page" disabled={page === 1} onClick={() => setPage(page - 1)}>
          <ChevronIcon dir="left" />
        </button>
        {pageNumbers(page, pageCount).map((n, i) => n === "gap" ? (
          <span key={`gap${i}`} className="pager__gap" aria-hidden="true">
            …
          </span>
        ) : (
          <button
            key={n}
            type="button"
            className="pager__page"
            aria-current={n === page ? "page" : undefined}
            aria-label={`Page ${n}`}
            onClick={() => setPage(n)}
          >
            {n}
          </button>
        ))}
        <button type="button" aria-label="Next page" disabled={page === pageCount} onClick={() => setPage(page + 1)}>
          <ChevronIcon dir="right" />
        </button>
        <button type="button" aria-label="Last page" disabled={page === pageCount} onClick={() => setPage(pageCount)}>
          <PageEdgeIcon dir="last" />
        </button>
      </nav>
    </div>
  );
}
