import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { bytes, type BrowsePage, type Entry, type ScopeEntry } from "../../api/knowledgeBases";
import { Alert, when } from "../../components/common";
import { ChevronIcon, FileIcon, FolderIcon, SearchIcon } from "../../components/Icons";
import { Select } from "../../components/Select";
import { SortHeader, useSort } from "../../components/Sort";

/**
 * Pick the folders and files to sync, browsing SharePoint one folder at a time (like Amazon
 * Quick's "Add files or folders"): the current folder is a list; opening a folder replaces the
 * list with its contents, and the breadcrumb goes back up.
 *
 * The selection is a list of decisions (INCLUDE / EXCLUDE) on items; the closest decision at or
 * above an item says whether it's in. Ticking a folder takes it and everything below it, now and
 * later; unticking something inside a ticked folder leaves it out. A folder with a different
 * choice somewhere below it shows as partly ticked. Choices below an item are cleared when it's toggled.
 *
 * "Whole library" is one INCLUDE on the library's own root (path ""): everything, including what's
 * added at the top level later. It's chosen only with the Content dropdown, never by ticking rows,
 * and then the tree is read-only (browse, no ticking): nothing can be left out of it.
 * There's no "tick everything shown" box: to take a whole folder, tick the folder itself.
 */
export function ScopePicker({
  rootId,
  rootName,
  load,
  value,
  onChange,
  disabled = false,
}: {
  rootId: string;
  rootName: string;
  load: (itemId: string, cursor?: string) => Promise<BrowsePage>;
  value: ScopeEntry[];
  onChange: (next: ScopeEntry[]) => void;
  disabled?: boolean;
}) {
  // Where we are: the library, then each folder opened, with its path in the library.
  const [trail, setTrail] = useState<{ id: string; name: string; path: string }[]>([{ id: rootId, name: rootName, path: "" }]);
  // Each opened folder: what's loaded so far, the cursor for its next page, and whether a page is on the way.
  const [cache, setCache] = useState<Record<string, Folder>>({});
  const [query, setQuery] = useState("");
  const here = trail[trail.length - 1];
  const cacheRef = useRef(cache);
  cacheRef.current = cache;
  const inFlight = useRef(new Set<string>());

  /** Load a folder's next page (its first, if nothing is loaded yet). One at a time per folder. */
  const loadMore = useCallback(
    (id: string) => {
      const st = cacheRef.current[id];
      if (inFlight.current.has(id) || (st && st.next === null && !st.error)) return;
      inFlight.current.add(id);
      setCache((c) => ({ ...c, [id]: { items: c[id]?.items ?? [], next: c[id]?.next ?? null, loading: true } }));
      load(id, st?.next ?? undefined)
        .then((page) => setCache((c) => ({ ...c, [id]: { items: [...(c[id]?.items ?? []), ...page.items], next: page.next, loading: false } })))
        .catch((err) => setCache((c) => ({ ...c, [id]: { ...c[id], loading: false, error: err instanceof Error ? err.message : "Couldn't load." } })))
        .finally(() => inFlight.current.delete(id));
    },
    [load],
  );

  useEffect(() => {
    if (!cacheRef.current[here.id]) loadMore(here.id);
  }, [here.id, loadMore]);

  const loaded = cache[here.id];
  const entries = loaded && (loaded.items.length > 0 || (!loaded.loading && !loaded.error)) ? loaded.items : null;
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (entries ?? []).filter((e) => !q || e.name.toLowerCase().includes(q));
  }, [entries, query]);

  const { sorted, sort, toggle: sortBy } = useSort(
    filtered,
    {
      name: { value: (e) => `${e.kind === "FOLDER" ? 0 : 1}${e.name.toLowerCase()}` }, // folders first
      size: { value: (e) => e.size, desc: true },
      modified: { value: (e) => e.modified_at, desc: true },
    },
    { key: "name", dir: "asc" },
  );

  // Searching or sorting by Size / Last modified needs the whole folder: load the rest first.
  const needAll = query.trim() !== "" || sort.key !== "name" || sort.dir !== "asc";
  useEffect(() => {
    if (needAll && loaded?.next && !loaded.loading && !loaded.error) loadMore(here.id);
  }, [needAll, loaded, here.id, loadMore]);

  // Scrolling near the end of the list loads the next page.
  const listRef = useRef<HTMLDivElement>(null);
  const endRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const end = endRef.current;
    if (!end || !loaded?.next) return;
    const seen = new IntersectionObserver((hits) => hits.some((h) => h.isIntersecting) && loadMore(here.id),
      { root: listRef.current, rootMargin: "200px" });
    seen.observe(end);
    return () => seen.disconnect();
  }, [loaded?.next, here.id, loadMore]);

  function go(index: number) {
    setTrail((t) => t.slice(0, index + 1));
    setQuery("");
  }

  function into(e: Entry) {
    setTrail((t) => [...t, { id: e.item_id, name: e.name, path: `${here.path}/${e.name}` }]);
    setQuery("");
  }

  function toggle(e: Entry, path: string) {
    const st = state(value, e, path);
    const want = st !== "on"; // partly ticked or off -> tick all; ticked -> untick
    const rest = value.filter((v) => v.item_id !== e.item_id && !v.path.startsWith(path + "/"));
    const inherited = decision(rest, path, "");
    const next = [...rest];
    if (want && inherited !== "INCLUDE") next.push({ item_id: e.item_id, kind: e.kind, mode: "INCLUDE", path });
    if (!want && inherited === "INCLUDE") next.push({ item_id: e.item_id, kind: e.kind, mode: "EXCLUDE", path });
    onChange(next);
  }

  const whole = isWholeLibrary(value);
  const wholeLibrary = (): ScopeEntry[] => [{ item_id: rootId, kind: "FOLDER", mode: "INCLUDE", path: "" }];

  const shown = sorted.map((e) => ({ e, path: `${here.path}/${e.name}` }));

  return (
    <div className="picker">
      <div className="picker__mode">
        <label className="form-field">
          <span>Content</span>
          <Select value={whole ? "whole" : "some"} disabled={disabled}
            onChange={(e) => onChange(e.target.value === "whole" ? wholeLibrary() : [])}>
            <option value="whole">Whole library</option>
            <option value="some">Selected folders and files</option>
          </Select>
        </label>
        {!whole && <p className="picker__summary" aria-live="polite">{describeScope(value)}</p>}
      </div>
      <div className="toolbar picker__toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder="Search this folder" aria-label="Search this folder" />
        </label>
      </div>

      <nav className="crumbs" aria-label="Folder">
        {trail.map((t, i) => (
          <span key={t.id} className="crumbs__item">
            {i > 0 && <ChevronIcon dir="right" />}
            {i < trail.length - 1 ? (
              <button type="button" className="crumbs__link" onClick={() => go(i)}>
                {t.name}
              </button>
            ) : (
              <span className="crumbs__here" aria-current="location">{t.name}</span>
            )}
          </span>
        ))}
      </nav>

      <div className="picker__list" ref={listRef}>
        {loaded?.error && !loaded.items.length ? (
          <Alert>{loaded.error}</Alert>
        ) : entries === null ? (
          <p className="admin-message">Loading…</p>
        ) : entries.length === 0 ? (
          <p className="admin-message">This folder is empty.</p>
        ) : filtered.length === 0 ? (
          <p className="admin-message">Nothing matches.</p>
        ) : (
          <table className="data-table picker__table">
            <colgroup>
              <col style={{ width: "48px" }} />
              <col />
              <col style={{ width: "110px" }} />
              <col style={{ width: "190px" }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">
                  <span className="visually-hidden">Sync</span>
                </th>
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={sortBy} />
                <SortHeader label="Size" sortKey="size" sort={sort} onSort={sortBy} />
                <SortHeader label="Last modified" sortKey="modified" sort={sort} onSort={sortBy} />
              </tr>
            </thead>
            <tbody>
              {shown.map(({ e, path }) => {
                const st = state(value, e, path);
                return (
                  <tr key={e.item_id} className={whole || st !== "off" ? "row--selected" : undefined}
                    onDoubleClick={() => e.kind === "FOLDER" && into(e)}>
                    <td>
                      <TriCheck state={whole ? "on" : st} disabled={disabled || whole} label={e.name} onChange={() => toggle(e, path)} />
                    </td>
                    <td>
                      <div className="item-name">
                        <span className="item-name__icon">{e.kind === "FOLDER" ? <FolderIcon /> : <FileIcon />}</span>
                        {e.kind === "FOLDER" ? (
                          <button type="button" className="link-btn truncate" onClick={() => into(e)}>
                            {e.name}
                          </button>
                        ) : (
                          <span className="truncate">{e.name}</span>
                        )}
                      </div>
                    </td>
                    <td className="muted">{e.kind === "FILE" ? bytes(e.size) : `${e.child_count ?? 0} item${e.child_count === 1 ? "" : "s"}`}</td>
                    <td className="muted">{when(e.modified_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {loaded && loaded.items.length > 0 && (
          <>
            {loaded.loading && <p className="admin-message picker__more">Loading…</p>}
            {loaded.error && <Alert>{loaded.error}</Alert>}
            <div ref={endRef} className="picker__end" aria-hidden="true" />
          </>
        )}
      </div>
    </div>
  );
}

interface Folder {
  items: Entry[];
  next: string | null; // cursor for the next page; null once everything is loaded
  loading: boolean;
  error?: string;
}

/** The decision that applies to an item: its own, or the closest one above it. */
function decision(scope: ScopeEntry[], path: string, itemId: string): ScopeEntry["mode"] | null {
  const own = scope.find((s) => s.item_id === itemId);
  if (own) return own.mode;
  let best: ScopeEntry | null = null;
  for (const s of scope) {
    if (path.startsWith(s.path + "/") && (!best || s.path.length > best.path.length)) best = s;
  }
  return best?.mode ?? null;
}

/** on / off / partly (a folder with a different choice somewhere below it). */
function state(scope: ScopeEntry[], e: Entry, path: string): "on" | "off" | "partly" {
  const on = decision(scope, path, e.item_id) === "INCLUDE";
  if (e.kind === "FOLDER") {
    const below = scope.filter((s) => s.path.startsWith(path + "/"));
    if (below.some((s) => s.mode === (on ? "EXCLUDE" : "INCLUDE"))) return "partly";
  }
  return on ? "on" : "off";
}

function TriCheck({ state: st, disabled, label, onChange }: {
  state: "on" | "off" | "partly"; disabled: boolean; label: string; onChange: () => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = st === "partly";
  }, [st]);
  return (
    <input ref={ref} type="checkbox" className="row-check" checked={st === "on"} disabled={disabled}
      aria-label={`Sync ${label}`} onChange={onChange} onClick={(e) => e.stopPropagation()} />
  );
}

/** The selection takes the whole library: an INCLUDE on its root (path ""). */
export function isWholeLibrary(scope: ScopeEntry[]): boolean {
  return scope.some((s) => s.path === "" && s.mode === "INCLUDE");
}

/** "2 folders and 3 files selected" — what the selection takes in at its top level. */
export function describeScope(scope: ScopeEntry[]): string {
  if (isWholeLibrary(scope)) {
    const out = scope.filter((s) => s.mode === "EXCLUDE").length;
    return "Whole library" + (out ? `, ${out} left out` : "");
  }
  const inc = scope.filter((s) => s.mode === "INCLUDE");
  const folders = inc.filter((s) => s.kind === "FOLDER").length;
  const files = inc.length - folders;
  const parts = [];
  if (folders) parts.push(`${folders} folder${folders === 1 ? "" : "s"}`);
  if (files) parts.push(`${files} file${files === 1 ? "" : "s"}`);
  const out = scope.length - inc.length;
  return (parts.join(" and ") || "Nothing") + " selected" + (out ? `, ${out} left out` : "");
}
