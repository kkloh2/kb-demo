import { useCallback, useEffect, useRef, useState } from "react";
import type { ListParams, Page } from "../api/paging";
import type { SortDir, SortState } from "./Sort";

/**
 * A table whose rows are paged, searched and sorted on the server (see the TABLES rule in
 * tokens.css). It keeps the page, page size, sort and search box; asks `load` for one page whenever
 * one of them, or `filters`, changes (the search after a short pause); and goes back to page 1
 * when the search, sort, filters or page size change. Answers to older requests are ignored.
 *
 *   const list = useServerList((p) => listUsers(token, p, { include_inactive: true }), COLUMNS, { key: "lan_id", dir: "asc" }, fail);
 *   <SortHeader sort={list.sort} onSort={list.toggle} …/>   rows: list.rows   <Pager {...list.pager} />
 *
 * `columns` says which keys sort and which start largest/newest first (desc). `filters` is anything
 * else the list is filtered by (pass a stable string or primitive values). `reload()` fetches the
 * same page again (e.g. after an action).
 */
export function useServerList<T, K extends string, E extends object = object>(
  load: (params: ListParams) => Promise<Page<T> & E>,
  columns: Record<K, { desc?: boolean }>,
  initial: SortState<NoInfer<K>>,
  onError: (err: unknown) => void,
  filters: unknown = null,
  initialSize = 25,
) {
  const [data, setData] = useState<(Page<T> & E) | null>(null);
  const [loading, setLoading] = useState(true);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSizeState] = useState(initialSize);
  const [sort, setSort] = useState<SortState<K>>(initial);
  const [query, setQueryState] = useState("");
  const [search, setSearch] = useState(""); // the query, once typing pauses
  const [tick, setTick] = useState(0);
  const loader = useRef(load);
  loader.current = load;
  const failed = useRef(onError);
  failed.current = onError;
  const latest = useRef(0);
  const filterKey = JSON.stringify(filters);

  // Search after a short pause in typing.
  useEffect(() => {
    const id = window.setTimeout(() => setSearch(query), 250);
    return () => window.clearTimeout(id);
  }, [query]);

  // A new search, filter or sort starts again at page 1.
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    setPage(1);
  }, [search, filterKey, sort.key, sort.dir]);

  useEffect(() => {
    const id = ++latest.current;
    setLoading(true);
    loader
      .current({ page, page_size: pageSize, q: search, sort: sort.key, dir: sort.dir })
      .then((d) => {
        if (id !== latest.current) return;
        // Past the end (e.g. the last row of the last page was removed): go to the last page.
        const last = Math.max(1, Math.ceil(d.total / pageSize));
        if (page > last) setPage(last);
        else setData(d);
      })
      .catch((e) => id === latest.current && failed.current(e))
      .finally(() => id === latest.current && setLoading(false));
  }, [page, pageSize, search, sort.key, sort.dir, filterKey, tick]);

  const toggle = useCallback(
    (key: K) =>
      setSort((s) =>
        s.key === key ? { key, dir: (s.dir === "asc" ? "desc" : "asc") as SortDir } : { key, dir: columns[key]?.desc ? "desc" : "asc" },
      ),
    // columns is a constant table per list
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );

  const total = data?.total ?? 0;
  return {
    data,
    rows: data?.items ?? [],
    total,
    loading,
    sort,
    toggle,
    /** Sort by a column in a direction (e.g. from a "Sort by" menu), from the first page. */
    sortBy: useCallback((key: K, dir: SortDir) => { setSort({ key, dir }); setPage(1); }, []),
    query,
    setQuery: setQueryState,
    searching: search.trim() !== "",
    reload: useCallback(() => setTick((n) => n + 1), []),
    pager: {
      page,
      pageCount: Math.max(1, Math.ceil(total / pageSize)),
      pageSize,
      setPage,
      setPageSize: (n: number) => {
        setPageSizeState(n);
        setPage(1);
      },
    },
  };
}
