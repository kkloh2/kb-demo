import { listBusinessDomains, type BusinessDomain } from "../../api/dataProducts";
import { Alert, ErrorMessage, when, type Message } from "../../components/common";
import { PlusIcon, SearchIcon } from "../../components/Icons";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";

const COLUMNS = { name: {}, updated: { desc: true } };

/** The business domains the person sees (shared with them, or holding a data product they see): paged, searched
 *  and sorted on the server. Administrators create them. */
export function BusinessDomainsPanel({ token, refresh, error, notice, onClearNotice, onError, onNew, onOpen }: {
  token: string;
  refresh: number; // bump to load the list again (e.g. after a domain was deleted)
  error: string | null;
  notice: Message | null;
  onClearNotice: () => void;
  onError: (err: unknown) => void;
  onNew: () => void;
  onOpen: (d: BusinessDomain) => void;
}) {
  const list = useServerList((p) => listBusinessDomains(token, p), COLUMNS, { key: "name", dir: "asc" }, onError, refresh);
  const { rows, sort, toggle, pager } = list;
  const st = list.data?.stats;

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Business Domains</h1>
      </div>

      <ul className="stats" aria-label="Summary">
        <li className="stat">
          <span className="stat__value">{st?.business_domains ?? "–"}</span>
          <span className="stat__label">Business domains</span>
        </li>
        <li className="stat">
          <span className="stat__value">{st?.products ?? "–"}</span>
          <span className="stat__label">Data products</span>
        </li>
        <li className="stat">
          <span className="stat__value">{st?.updated_24h ?? "–"}</span>
          <span className="stat__label">Updated in the last 24 hours</span>
        </li>
      </ul>

      <section className="panel" aria-label="Business domains">
        <Alert tone={notice?.tone} onClose={onClearNotice}>{notice?.text}</Alert>

        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder="Search business domains"
              aria-label="Search business domains" />
          </label>
          {list.data?.can_create && (
            <button type="button" className="btn-primary toolbar__action" onClick={onNew}>
              <PlusIcon />
              Create business domain
            </button>
          )}
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading business domains…</p>
        ) : list.data.stats.business_domains === 0 ? (
          <p className="admin-message">No business domains yet.</p>
        ) : list.total === 0 ? (
          <p className="admin-message">Nothing matches.</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col style={{ width: "28%" }} />
                <col />
                <col style={{ width: "200px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Description" sort={sort} onSort={toggle} />
                  <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => (
                  <tr key={d.id} className="row--link" tabIndex={0} aria-label={`Open ${d.name}`} onClick={() => onOpen(d)}
                    onKeyDown={(e) => e.key === "Enter" && onOpen(d)}>
                    <td className="truncate">{d.name}</td>
                    <td className={d.description ? "truncate" : "truncate muted"}>{d.description || "—"}</td>
                    <td>{when(d.updated_at)}</td>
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
