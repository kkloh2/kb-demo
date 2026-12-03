import { useEffect, useRef, useState } from "react";
import { listKbs, type Kb, type KbList as KbListData } from "../../api/knowledgeBases";
import { Alert, ErrorMessage, when, type Message } from "../../components/common";
import { PlusIcon, SearchIcon } from "../../components/Icons";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { Select } from "../../components/Select";
import { SortHeader } from "../../components/Sort";
import { KB_STATUSES, KbStatusPill, kbLabel } from "./pills";


const AVAILABLE = ["ADDED", "MODIFIED", "UNMODIFIED"] as const;
export const availableFiles = (kb: Kb) => AVAILABLE.reduce((n, s) => n + (kb.files[s] ?? 0), 0);

const COLUMNS = { name: {}, status: {}, updated: { desc: true }, last: { desc: true } };
const POLL_MS = 3000;

/** The knowledge bases the person can see: paged, searched, filtered and sorted on the server. Polls while
 *  any of them is syncing. `onLoaded` passes each answer up (e.g. can_create for the detail page). */
export function KbList({ token, refresh, error, notice, onClearNotice, onError, onLoaded, onNew, onOpen }: {
  token: string;
  refresh: number; // bump to load the list again
  error: string | null;
  notice: Message | null;
  onClearNotice: () => void;
  onError: (err: unknown) => void;
  onLoaded: (list: KbListData) => void;
  onNew: () => void;
  onOpen: (kb: Kb) => void;
}) {
  const [status, setStatus] = useState("");
  const list = useServerList((p) => listKbs(token, p, status), COLUMNS, { key: "name", dir: "asc" }, onError, { status, refresh });
  const { rows, sort, toggle, pager } = list;
  const canCreate = !!list.data?.can_create;
  const st = list.data?.stats;
  const stats = st ? { total: st.total, changed: st.changed_24h, synced: st.synced_24h, upToDate: st.up_to_date } : null;
  const loaded = useRef(onLoaded);
  loaded.current = onLoaded;
  useEffect(() => {
    if (list.data) loaded.current(list.data);
  }, [list.data]);
  // While something is syncing, keep the list current.
  const running = (st?.running ?? 0) > 0;
  const reload = list.reload;
  useEffect(() => {
    if (!running) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [running, reload]);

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
      <section className="panel" aria-label="Knowledge bases">
        <Alert tone={notice?.tone} onClose={onClearNotice}>{notice?.text}</Alert>

        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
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
          {canCreate && (
            <button type="button" className="btn-primary toolbar__action" onClick={onNew}>
              <PlusIcon />
              Create knowledge base
            </button>
          )}
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading knowledge bases…</p>
        ) : list.data.stats.total === 0 ? (
          <p className="admin-message">No knowledge bases yet.</p>
        ) : list.total === 0 ? (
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
