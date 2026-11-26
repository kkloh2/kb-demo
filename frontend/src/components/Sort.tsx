import { useMemo, useRef, useState } from "react";
import { SortIcon } from "./Icons";

export type SortDir = "asc" | "desc";
export type SortState<K extends string> = { key: K; dir: SortDir };
type Value = string | number | boolean | null | undefined;

/** A sortable column: how to read its value, and whether it starts newest/largest first. */
export type SortColumn<T> = { value: (item: T) => Value; desc?: boolean };

function compare(a: Value, b: Value): number {
  const empty = (v: Value) => v === null || v === undefined || v === "";
  if (empty(a) || empty(b)) return empty(a) === empty(b) ? 0 : empty(a) ? 1 : -1; // blanks last
  if (typeof a === "number" && typeof b === "number") return a - b;
  return String(a).localeCompare(String(b), undefined, { sensitivity: "base", numeric: true });
}

/**
 * Client-side sorting for a table (see the TABLES rule in tokens.css). Every table starts sorted by
 * its `initial` column. Clicking a header sorts by it (dates and counts largest/newest first, text
 * A–Z); clicking it again reverses. Blanks always go last.
 */
export function useSort<T, K extends string>(items: T[], columns: Record<K, SortColumn<T>>, initial: SortState<NoInfer<K>>) {
  const [sort, setSort] = useState<SortState<K>>(initial);
  const cols = useRef(columns);
  cols.current = columns;

  const sorted = useMemo(() => {
    const read = cols.current[sort.key].value;
    const out = [...items].sort((a, b) => compare(read(a), read(b)));
    return sort.dir === "asc" ? out : out.reverse();
  }, [items, sort]);

  function toggle(key: K) {
    setSort((s) =>
      s.key === key ? { key, dir: s.dir === "asc" ? "desc" : "asc" } : { key, dir: cols.current[key].desc ? "desc" : "asc" },
    );
  }

  return { sorted, sort, toggle };
}

interface HeaderProps<K extends string> {
  label: string;
  sortKey?: K; // left out: a plain header
  sort: SortState<K>;
  onSort: (key: K) => void;
}

/** A table header with its sort button, or a plain one when `sortKey` is left out. */
export function SortHeader<K extends string>({ label, sortKey, sort, onSort }: HeaderProps<K>) {
  const active = sortKey !== undefined && sort.key === sortKey;
  return (
    <th scope="col" aria-sort={sortKey ? (active ? (sort.dir === "asc" ? "ascending" : "descending") : "none") : undefined}>
      <div className="table-th">
        <span className="table-th__label">
          {label}
        </span>
        {sortKey && (
          <button type="button" className="table-sort" aria-label={`Sort by ${label}`}
            onClick={() => onSort(sortKey)}>
            <SortIcon dir={active ? sort.dir : "none"} />
          </button>
        )}
      </div>
    </th>
  );
}
