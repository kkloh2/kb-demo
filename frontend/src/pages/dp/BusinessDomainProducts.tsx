import { useState, type FormEvent } from "react";
import {
  connectDps,
  disconnectDp,
  dpCandidates,
  listConnectedDps,
  MANAGE,
  type ConnectedDp,
  type BusinessDomain,
  type DpCandidate,
} from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { Alert, Confirm, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { EyeIcon, PlusIcon, SearchIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SelectAll } from "../../components/SelectAll";
import { SortHeader } from "../../components/Sort";

const COLUMNS = { name: {}, product_status: {}, connected: { desc: true } };
const CANDIDATE_COLUMNS = { name: {}, domain: {}, updated: { desc: true } };

/**
 * The data products connected to a business domain, like a space's knowledge bases. Everyone who sees the
 * business domain sees which are connected; opening one needs access to that data product itself (the eye).
 * Its owners (and administrators) connect ones they can open, several at once, and disconnect them;
 * the data products themselves aren't changed.
 */
export function BusinessDomainProducts({ token, domain, onOpen, onChanged, onSessionEnded }: {
  token: string;
  domain: BusinessDomain;
  onOpen: (dpId: string) => void;
  onChanged: () => void; // connected or disconnected: refresh the domain's count
  onSessionEnded: (m: string) => void;
}) {
  const canManage = domain.permissions.includes(MANAGE);
  const [connecting, setConnecting] = useState(false);
  const [removing, setRemoving] = useState<ConnectedDp | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  const list = useServerList((p) => listConnectedDps(token, domain.id, p), COLUMNS, { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;

  return (
    <section className="panel" aria-label="Data products">
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
            placeholder="Search products" aria-label="Search data products" />
        </label>
        {canManage && (
          <button type="button" className="btn-primary toolbar__action" onClick={() => { setNotice(null); setConnecting(true); }}>
            <PlusIcon />
            Connect data products
          </button>
        )}
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading data products…</p>
      ) : list.total === 0 ? (
        <p className="admin-message">{list.searching ? "Nothing matches." : "No data products connected yet."}</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col />
              <col style={{ width: "160px" }} />
              <col style={{ width: "200px" }} />
              <col style={{ width: "88px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Status" sortKey="product_status" sort={sort} onSort={toggle} />
                <SortHeader label="Connected" sortKey="connected" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((d) => (
                <tr key={d.dp_id}>
                  <td className="truncate">{d.name}</td>
                  <td className={d.product_status ? "truncate" : "muted"}>{d.product_status || "—"}</td>
                  <td>{when(d.connected_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Open ${d.name}`} disabled={!d.can_open}
                      onClick={() => onOpen(d.dp_id)}>
                      <EyeIcon />
                    </button>
                    <button type="button" className="row-btn row-btn--danger" aria-label={`Disconnect ${d.name}`}
                      disabled={!canManage} onClick={() => setRemoving(d)}>
                      <TrashIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager {...pager} />
        </>
      )}

      <Modal open={connecting} size="large" title="Connect data products" onClose={() => setConnecting(false)}>
        {connecting && (
          <ConnectDialog token={token} domain={domain} onCancel={() => setConnecting(false)} onSessionEnded={onSessionEnded}
            onConnected={(names) => {
              setConnecting(false);
              list.reload();
              onChanged();
              setNotice(success(names.length === 1 ? `Connected ${names[0]}.` : `Connected ${names.length} data products.`));
            }} />
        )}
      </Modal>

      <Modal open={removing !== null} title="Disconnect data product" onClose={() => setRemoving(null)}>
        {removing && (
          <Confirm
            message={`Disconnect ${removing.name} from this business domain? The data product itself isn't changed.`}
            confirmLabel="Disconnect"
            busyLabel="Disconnecting…"
            icon={<TrashIcon />}
            onCancel={() => setRemoving(null)}
            onConfirm={async () => {
              await disconnectDp(token, domain.id, removing.dp_id);
              list.reload();
              onChanged();
              setNotice(success(`Disconnected ${removing.name}.`));
              setRemoving(null);
            }}
          />
        )}
      </Modal>
    </section>
  );
}

/** Pick data products you can open (a paged list, ticked on the right) and connect them, all or none. */
function ConnectDialog({ token, domain, onCancel, onConnected, onSessionEnded }: {
  token: string;
  domain: BusinessDomain;
  onCancel: () => void;
  onConnected: (names: string[]) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [chosen, setChosen] = useState<Map<string, string>>(new Map()); // id -> name, kept across pages
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { error: loadError, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => dpCandidates(token, domain.id, p), CANDIDATE_COLUMNS, { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;
  const onPage = rows.filter((d) => chosen.has(d.dp_id)).length;

  const tick = (d: DpCandidate) =>
    setChosen((c) => {
      const next = new Map(c);
      if (next.has(d.dp_id)) next.delete(d.dp_id);
      else next.set(d.dp_id, d.name);
      return next;
    });
  const tickPage = (on: boolean) =>
    setChosen((c) => {
      const next = new Map(c);
      for (const d of rows) {
        if (on) next.set(d.dp_id, d.name);
        else next.delete(d.dp_id);
      }
      return next;
    });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await connectDps(token, domain.id, [...chosen.keys()]);
      onConnected([...chosen.values()]);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't connect the data products.");
      setBusy(false);
    }
  }

  return (
    <form noValidate onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} autoFocus onChange={(e) => list.setQuery(e.target.value)}
              placeholder="Search products" aria-label="Search data products" />
          </label>
        </div>
        {loadError ? (
          <ErrorMessage>{loadError}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading data products…</p>
        ) : list.total === 0 ? (
          <p className="admin-message">{list.searching ? "Nothing matches." : "No data products to connect."}</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "175px" }} />
                <col style={{ width: "175px" }} />
                <col style={{ width: "48px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Domain" sortKey="domain" sort={sort} onSort={toggle} />
                  <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                  <th scope="col">
                    <SelectAll total={rows.length} chosen={onPage} onChange={tickPage} />
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((d) => (
                  <tr key={d.dp_id} className={chosen.has(d.dp_id) ? "row--selected" : undefined}>
                    <td className="truncate">{d.name}</td>
                    <td className={d.product_domain ? "truncate" : "muted"}>{d.product_domain || "—"}</td>
                    <td>{when(d.updated_at)}</td>
                    <td>
                      <input type="checkbox" className="row-check" aria-label={`Select ${d.name}`}
                        checked={chosen.has(d.dp_id)} onChange={() => tick(d)} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy || chosen.size === 0}>
          <PlusIcon />
          {busy ? "Connecting…" : "Connect"}
        </button>
      </div>
    </form>
  );
}
