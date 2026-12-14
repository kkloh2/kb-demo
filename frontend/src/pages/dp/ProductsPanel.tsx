import { useCallback, useEffect, useRef, useState } from "react";
import { listDps, type Dp, type DpList } from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { Alert, ErrorMessage, success, type Message } from "../../components/common";
import { PlusIcon, SearchIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { Select } from "../../components/Select";
import { SortHeader } from "../../components/Sort";
import "../../styles/kb.css";
import { DpCreate } from "./DpCreate";

/** "14 Dec 2026" in the viewer's time zone. */
const day = (iso: string) =>
  new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
    .toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });

const COLUMNS = {
  name: {}, domain: {}, created: { desc: true }, updated: { desc: true },
};

/** The data products the person can see, on the Product Dashboard: with the product contract's domain as a filter
 *  and a column, and creating one. Paged, searched, filtered and sorted on the server. A row opens the data product
 *  (`onOpen`). A domain's page lists its connected ones itself (BusinessDomainProducts). */
export function ProductsPanel({ token, onOpen, onLoaded, onSessionEnded }: {
  token: string;
  onOpen: (dp: Dp) => void;
  onLoaded?: (list: DpList) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [productDomain, setProductDomain] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const [creating, setCreating] = useState(false);
  const ended = useRef(onSessionEnded);
  ended.current = onSessionEnded;
  const loaded = useRef(onLoaded);
  loaded.current = onLoaded;

  const fail = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) ended.current(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  }, []);

  const list = useServerList(
    (p) => listDps(token, p, { product_domain: productDomain }), COLUMNS,
    { key: "name", dir: "asc" }, fail, { productDomain, refresh });
  const { rows, sort, toggle, pager } = list;
  const data = list.data;
  useEffect(() => {
    if (!data) return;
    setError(null);
    loaded.current?.(data);
  }, [data]);
  // Nothing at all (as opposed to nothing matching the search or the filters).
  const none = data?.stats.total === 0;

  return (
    <>
      <section className="panel" aria-label="Data products">
        <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
              placeholder="Search products" aria-label="Search data products" />
          </label>
          <label className="filter">
            <span className="visually-hidden">Domain</span>
            <Select value={productDomain} onChange={(e) => setProductDomain(e.target.value)}>
              <option value="">All domains</option>
              {(data?.product_domains ?? []).map((d) => (
                <option key={d} value={d}>
                  {d}
                </option>
              ))}
            </Select>
          </label>
          {data?.can_create && (
            <button type="button" className="btn-primary toolbar__action" onClick={() => { setNotice(null); setCreating(true); }}>
              <PlusIcon />
              Create data product
            </button>
          )}
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : data === null ? (
          <p className="admin-message">Loading data products…</p>
        ) : none ? (
          <p className="admin-message">No data products yet.</p>
        ) : list.total === 0 ? (
          <p className="admin-message">Nothing matches.</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "120px" }} />
                <col style={{ width: "130px" }} />
                <col style={{ width: "164px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Domain" sortKey="domain" sort={sort} onSort={toggle} />
                  <SortHeader label="Created" sortKey="created" sort={sort} onSort={toggle} />
                  <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => (
                  <tr key={d.id} className="row--link" tabIndex={0}
                    aria-label={`Open ${d.name}`} onClick={() => onOpen(d)}
                    onKeyDown={(e) => e.target === e.currentTarget && e.key === "Enter" && onOpen(d)}>
                    <td className="truncate">{d.name}</td>
                    <td className={d.product_domain ? "truncate" : "muted"}>{d.product_domain || "—"}</td>
                    <td>{day(d.created_at)}</td>
                    <td>{day(d.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </section>

      <Modal open={creating} title="Create data product" size="large" onClose={() => setCreating(false)}>
        {creating && data && (
          <DpCreate
            token={token}
            onCancel={() => setCreating(false)}
            onCreated={(d) => {
              setCreating(false);
              setNotice(success(`Created ${d.name}.`));
              setRefresh((n) => n + 1);
            }}
            onSessionEnded={onSessionEnded}
          />
        )}
      </Modal>
    </>
  );
}
