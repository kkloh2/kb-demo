import { useMemo, useState } from "react";
import type { Kb } from "../../api/knowledgeBases";
import { Alert, ErrorMessage, when, type Message } from "../../components/common";
import { PlusIcon, SearchIcon } from "../../components/Icons";
import { Pager, usePagination } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SortHeader, useSort } from "../../components/Sort";
import { KB_STATUSES, KbStatusPill, kbLabel } from "./pills";

const DAY_MS = 24 * 3600 * 1000;

const AVAILABLE = ["ADDED", "MODIFIED", "UNMODIFIED"] as const;
export const availableFiles = (kb: Kb) => AVAILABLE.reduce((n, s) => n + (kb.files[s] ?? 0), 0);

/** Every knowledge base the person can see. */
export function KbList({
  items,
  canCreate,
  error,
  notice,
  onClearNotice,
  onNew,
  onOpen,
}: {
  items: Kb[] | null;
  canCreate: boolean;
  error: string | null;
  notice: Message | null;
  onClearNotice: () => void;
  onNew: () => void;
  onOpen: (kb: Kb) => void;
}) {
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");

  const filtered = useMemo(() => {
    const qy = query.trim().toLowerCase();
    return (items ?? []).filter(
      (k) =>
        (!qy || k.name.toLowerCase().includes(qy) || k.library_name.toLowerCase().includes(qy)) &&
        (!status || k.sync_status === status),
    );
  }, [items, query, status]);

  // The cards above the list: over every knowledge base the person can see, not just the filtered ones.
  const stats = useMemo(() => {
    if (!items) return null;
    const since = Date.now() - DAY_MS;
    const recent = (iso: string | null) => !!iso && new Date(iso).getTime() >= since;
    return {
      total: items.length,
      changed: items.filter((k) => recent(k.last_changed_at)).length,
      synced: items.filter((k) => recent(k.last_sync_at)).length,
      upToDate: items.filter((k) => !k.running && k.sync_status === "READY").length, // last sync complete
    };
  }, [items]);

  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      name: { value: (k) => k.name },
      status: { value: (k) => kbLabel(k.sync_status) },
      updated: { value: (k) => k.updated_at, desc: true },
      last: { value: (k) => k.last_sync_at, desc: true },
    },
    { key: "name", dir: "asc" },
  );
  const { rows, ...pager } = usePagination(sorted);

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Knowledge bases</h1>
      </div>

      <ul className="stats" aria-label="Summary">
        <li className="stat">
          <span className="stat__value">{stats?.total ?? "–"}</span>
          <span className="stat__label">Total knowledge bases</span>
        </li>
        <li className="stat">
          <span className="stat__value">{stats?.changed ?? "–"}</span>
          <span className="stat__label">Modified in the last 24 hours</span>
        </li>
        <li className="stat">
          <span className="stat__value">{stats?.synced ?? "–"}</span>
          <span className="stat__label">Synced in the last 24 hours</span>
        </li>
        <li className="stat">
          <span className="stat__value">{stats?.upToDate ?? "–"}</span>
          <span className="stat__label">Up to date</span>
        </li>
      </ul>
      <section className="panel" aria-labelledby="kb-title">
        <div className="panel__head">
          <h2 id="kb-title" className="panel__title">
            Manage knowledge bases
          </h2>
          {canCreate && (
            <button type="button" className="btn-primary" onClick={onNew}>
              <PlusIcon />
              Create knowledge base
            </button>
          )}
        </div>

        <Alert tone={notice?.tone} onClose={onClearNotice}>{notice?.text}</Alert>

        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)}
              placeholder="Search knowledge bases" aria-label="Search knowledge bases" />
          </label>
          <label className="filter">
            <span className="visually-hidden">Status</span>
            <Select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              {KB_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {kbLabel(s)}
                </option>
              ))}
            </Select>
          </label>
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : items === null ? (
          <p className="admin-message">Loading knowledge bases…</p>
        ) : items.length === 0 ? (
          <p className="admin-message">No knowledge bases yet.</p>
        ) : filtered.length === 0 ? (
          <p className="admin-message">Nothing matches.</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "170px" }} />
                <col style={{ width: "210px" }} />
                <col style={{ width: "210px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                  <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                  <SortHeader label="Last synced" sortKey="last" sort={sort} onSort={toggle} />
                </tr>
              </thead>
              <tbody>
                {rows.map((k) => {
                  return (
                    <tr key={k.id} className="row--link" tabIndex={0} aria-label={`Open ${k.name}`} onClick={() => onOpen(k)}
                      onKeyDown={(e) => e.key === "Enter" && onOpen(k)}>
                      <td className="truncate">{k.name}</td>
                      <td>
                        <KbStatusPill status={k.running ? "SYNCING" : k.sync_status} />
                      </td>
                      <td>{when(k.updated_at)}</td>
                      <td className={k.last_sync_at ? undefined : "muted"}>{k.last_sync_at ? when(k.last_sync_at) : "Never"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </section>
    </div>
  );
}
