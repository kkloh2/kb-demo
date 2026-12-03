/** Paged lists: every list API takes the same parameters and returns the same shape (backend app/core/paging.py). */

export interface Page<T> {
  items: T[];
  total: number; // rows matching the search and filters, across all pages
  page: number;
  page_size: number;
}

export interface ListParams {
  page: number;
  page_size: number;
  q: string;
  sort: string;
  dir: "asc" | "desc";
}

/** "page=1&page_size=25&q=…&sort=…&dir=…" plus the list's own filters (empty ones left out). */
export function listQuery(p: ListParams, filters: Record<string, string | number | boolean | null | undefined> = {}): string {
  const out = new URLSearchParams({ page: String(p.page), page_size: String(p.page_size), sort: p.sort, dir: p.dir });
  if (p.q.trim()) out.set("q", p.q.trim());
  for (const [k, v] of Object.entries(filters)) if (v !== null && v !== undefined && v !== "" && v !== false) out.set(k, String(v));
  return out.toString();
}
