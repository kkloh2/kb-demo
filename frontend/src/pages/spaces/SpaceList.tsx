import { listSpaces, type Space } from "../../api/spaces";
import { Alert, ErrorMessage, when, type Message } from "../../components/common";
import { PlusIcon, SearchIcon } from "../../components/Icons";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";

const COLUMNS = { name: {}, updated: { desc: true } };

/** Every space the person has a role on (platform admins: every space): paged, searched and sorted on the server.
 *  Their roles aren't shown here: what they can do is worked out when they open a space. */
export function SpaceList({ token, refresh, error, notice, onClearNotice, onError, onNew, onOpen }: {
  token: string;
  refresh: number; // bump to load the list again (e.g. after a space was deleted)
  error: string | null;
  notice: Message | null;
  onClearNotice: () => void;
  onError: (err: unknown) => void;
  onNew: () => void;
  onOpen: (s: Space) => void;
}) {
  const list = useServerList((p) => listSpaces(token, p), COLUMNS, { key: "name", dir: "asc" }, onError, refresh);
  const { rows, sort, toggle, pager } = list;
  const canCreate = !!list.data?.can_create;
  const st = list.data?.stats;
  const stats = st ? { total: st.spaces, updated: st.updated_24h } : null;

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Spaces</h1>
      </div>

      <ul className="stats" aria-label="Summary">
        <li className="stat">
          <span className="stat__value">{stats?.total ?? "–"}</span>
          <span className="stat__label">Spaces</span>
        </li>
        <li className="stat">
          <span className="stat__value">{stats?.updated ?? "–"}</span>
          <span className="stat__label">Updated in the last 24 hours</span>
        </li>
      </ul>

      <section className="panel" aria-label="Spaces">
        <Alert tone={notice?.tone} onClose={onClearNotice}>{notice?.text}</Alert>

        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder="Search spaces"
              aria-label="Search spaces" />
          </label>
          {canCreate && (
            <button type="button" className="btn-primary toolbar__action" onClick={onNew}>
              <PlusIcon />
              Create space
            </button>
          )}
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading spaces…</p>
        ) : list.data.stats.spaces === 0 ? (
          <p className="admin-message">No spaces yet.</p>
        ) : list.total === 0 ? (
          <p className="admin-message">Nothing matches.</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col style={{ width: "30%" }} />
                <col />
                <col style={{ width: "220px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Description" sort={sort} onSort={toggle} />
                  <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id} className="row--link" tabIndex={0} aria-label={`Open ${s.name}`} onClick={() => onOpen(s)}
                    onKeyDown={(e) => e.key === "Enter" && onOpen(s)}>
                    <td className="truncate">{s.name}</td>
                    <td className={s.description ? "truncate" : "truncate muted"}>{s.description || "—"}</td>
                    <td>{when(s.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </section>
    </div>
  );
}
