import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { bytes, type Entry, type ScopeEntry } from "../../api/knowledgeBases";
import { Alert, when } from "../../components/common";
import { ChevronIcon, FileIcon, FolderIcon, SearchIcon } from "../../components/Icons";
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
  load: (itemId: string) => Promise<Entry[]>;
  value: ScopeEntry[];
  onChange: (next: ScopeEntry[]) => void;
  disabled?: boolean;
}) {
  // Where we are: the library, then each folder opened, with its path in the library.
  const [trail, setTrail] = useState<{ id: string; name: string; path: string }[]>([{ id: rootId, name: rootName, path: "" }]);
  const [cache, setCache] = useState<Record<string, Entry[] | { error: string }>>({});
  const [query, setQuery] = useState("");
  const here = trail[trail.length - 1];

  const open = useCallback(
    (id: string) => {
      if (cache[id] && !("error" in cache[id])) return;
      load(id)
        .then((entries) => setCache((c) => ({ ...c, [id]: entries })))
        .catch((err) => setCache((c) => ({ ...c, [id]: { error: err instanceof Error ? err.message : "Couldn't load." } })));
    },
    [load, cache],
  );

  useEffect(() => open(here.id), [here.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const loaded = cache[here.id];
  const entries = loaded && !("error" in loaded) ? loaded : null;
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

  // The header box ticks every row shown.
  const shown = sorted.map((e) => ({ e, path: `${here.path}/${e.name}` }));
  const allOn = shown.length > 0 && shown.every(({ e, path }) => state(value, e, path) === "on");
  const someOn = shown.some(({ e, path }) => state(value, e, path) !== "off");
  function toggleAll() {
    let next = value;
    for (const { e, path } of shown) {
      const st = state(next, e, path);
      if (allOn ? st === "on" : st !== "on") {
        const rest = next.filter((v) => v.item_id !== e.item_id && !v.path.startsWith(path + "/"));
        const inherited = decision(rest, path, "");
        next = [...rest];
        if (!allOn && inherited !== "INCLUDE") next.push({ item_id: e.item_id, kind: e.kind, mode: "INCLUDE", path });
        if (allOn && inherited === "INCLUDE") next.push({ item_id: e.item_id, kind: e.kind, mode: "EXCLUDE", path });
      }
    }
    onChange(next);
  }

  return (
    <div className="picker">
      <div className="toolbar picker__toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder="Search this folder" aria-label="Search this folder" />
        </label>
        <span className="picker__summary">{describeScope(value)}</span>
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

      <div className="picker__list">
        {loaded && "error" in loaded ? (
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
                  <TriCheck state={allOn ? "on" : someOn ? "partly" : "off"} disabled={disabled}
                    label="everything in this folder" onChange={toggleAll} />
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
                  <tr key={e.item_id} className={st !== "off" ? "row--selected" : undefined}
                    onDoubleClick={() => e.kind === "FOLDER" && into(e)}>
                    <td>
                      <TriCheck state={st} disabled={disabled} label={e.name} onChange={() => toggle(e, path)} />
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
                    <td className="muted">{e.kind === "FILE" ? bytes(e.size) : `${e.child_count ?? 0} items`}</td>
                    <td className="muted">{when(e.modified_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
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

/** "2 folders and 3 files selected" — what the selection takes in at its top level. */
export function describeScope(scope: ScopeEntry[]): string {
  const inc = scope.filter((s) => s.mode === "INCLUDE");
  const folders = inc.filter((s) => s.kind === "FOLDER").length;
  const files = inc.length - folders;
  const parts = [];
  if (folders) parts.push(`${folders} folder${folders === 1 ? "" : "s"}`);
  if (files) parts.push(`${files} file${files === 1 ? "" : "s"}`);
  const out = scope.length - inc.length;
  return (parts.join(" and ") || "Nothing") + " selected" + (out ? `, ${out} left out` : "");
}
