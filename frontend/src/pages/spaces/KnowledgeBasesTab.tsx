import { useState, type FormEvent } from "react";
import { ApiError } from "../../api/http";
import {
  connectKbs,
  disconnectKb,
  kbCandidates,
  listConnectedKbs,
  type ConnectedKb,
  type KbCandidate,
  type SpaceDetail,
} from "../../api/spaces";
import { Alert, Confirm, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { EyeIcon, PlusIcon, SearchIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SelectAll } from "../../components/SelectAll";
import { SortHeader } from "../../components/Sort";

const COLUMNS = { name: {}, last: { desc: true }, connected: { desc: true } };
const CANDIDATE_COLUMNS = { name: {}, updated: { desc: true }, last: { desc: true } };
/**
 * Knowledge bases connected to the space: read-only here, kept up to date by their own syncs.
 * Everyone in the space sees which are connected; opening one's files needs access to that
 * knowledge base itself: the eye opens it in Knowledge bases. Owners (and platform administrators)
 * connect ones they can open, several at once, and disconnect them.
 */
export function KnowledgeBasesTab({ token, space, onOpenKb, onSessionEnded }: {
  token: string;
  space: SpaceDetail;
  onOpenKb: (kbId: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const canManage = space.access.manage;
  const [connecting, setConnecting] = useState(false);
  const [removing, setRemoving] = useState<ConnectedKb | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  const list = useServerList((p) => listConnectedKbs(token, space.id, p), COLUMNS, { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;

  return (
    <section className="panel" aria-label="Knowledge bases">
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
            placeholder="Search knowledge bases" aria-label="Search knowledge bases" />
        </label>
        {canManage && (
          <button type="button" className="btn-primary toolbar__action" onClick={() => { setNotice(null); setConnecting(true); }}>
            <PlusIcon />
            Connect knowledge base
          </button>
        )}
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading knowledge bases…</p>
      ) : list.total === 0 ? (
        <p className="admin-message">{list.searching ? "Nothing matches." : "No knowledge bases connected yet."}</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col />
              <col style={{ width: "200px" }} />
              <col style={{ width: "200px" }} />
              <col style={{ width: "88px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Last synced" sortKey="last" sort={sort} onSort={toggle} />
                <SortHeader label="Connected" sortKey="connected" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((k) => (
                <tr key={k.kb_id}>
                  <td className="truncate">{k.name}</td>
                  <td className={k.last_sync_at ? undefined : "muted"}>{k.last_sync_at ? when(k.last_sync_at) : "Never"}</td>
                  <td>{when(k.connected_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Open ${k.name}`} disabled={!k.can_open}
                      onClick={() => onOpenKb(k.kb_id)}>
                      <EyeIcon />
                    </button>
                    <button type="button" className="row-btn row-btn--danger" aria-label={`Disconnect ${k.name}`}
                      disabled={!canManage} onClick={() => setRemoving(k)}>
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

      <Modal open={connecting} size="large" title="Connect knowledge bases" onClose={() => setConnecting(false)}>
        {connecting && (
          <ConnectDialog token={token} space={space} onCancel={() => setConnecting(false)} onSessionEnded={onSessionEnded}
            onConnected={(names) => {
              setConnecting(false);
              list.reload();
              setNotice(success(names.length === 1 ? `Connected ${names[0]}.` : `Connected ${names.length} knowledge bases.`));
            }} />
        )}
      </Modal>

      <Modal open={removing !== null} title="Disconnect knowledge base" onClose={() => setRemoving(null)}>
        {removing && (
          <Confirm
            message={`Disconnect ${removing.name} from this space? The knowledge base itself isn't changed.`}
            confirmLabel="Disconnect"
            busyLabel="Disconnecting…"
            icon={<TrashIcon />}
            onCancel={() => setRemoving(null)}
            onConfirm={async () => {
              await disconnectKb(token, space.id, removing.kb_id);
              list.reload();
              setNotice(success(`Disconnected ${removing.name}.`));
              setRemoving(null);
            }}
          />
        )}
      </Modal>
    </section>
  );
}

/** Pick knowledge bases you can open (a paged list, ticked on the right) and connect them, all or none. */
function ConnectDialog({ token, space, onCancel, onConnected, onSessionEnded }: {
  token: string;
  space: SpaceDetail;
  onCancel: () => void;
  onConnected: (names: string[]) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [chosen, setChosen] = useState<Map<string, string>>(new Map()); // id -> name, kept across pages
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { error: loadError, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => kbCandidates(token, space.id, p), CANDIDATE_COLUMNS, { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;
  const onPage = rows.filter((k) => chosen.has(k.kb_id)).length;

  const tick = (k: KbCandidate) =>
    setChosen((c) => {
      const next = new Map(c);
      if (next.has(k.kb_id)) next.delete(k.kb_id);
      else next.set(k.kb_id, k.name);
      return next;
    });
  const tickPage = (on: boolean) =>
    setChosen((c) => {
      const next = new Map(c);
      for (const k of rows) {
        if (on) next.set(k.kb_id, k.name);
        else next.delete(k.kb_id);
      }
      return next;
    });

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await connectKbs(token, space.id, [...chosen.keys()]);
      onConnected([...chosen.values()]);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't connect the knowledge bases.");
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
              placeholder="Search knowledge bases" aria-label="Search knowledge bases" />
          </label>
        </div>
        {loadError ? (
          <ErrorMessage>{loadError}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading knowledge bases…</p>
        ) : list.total === 0 ? (
          <p className="admin-message">{list.searching ? "Nothing matches." : "No knowledge bases to connect."}</p>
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
                  <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                  <SortHeader label="Last synced" sortKey="last" sort={sort} onSort={toggle} />
                  <th scope="col">
                    <SelectAll total={rows.length} chosen={onPage} onChange={tickPage} />
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((k) => (
                  <tr key={k.kb_id} className={chosen.has(k.kb_id) ? "row--selected" : undefined}>
                    <td className="truncate">{k.name}</td>
                    <td>{when(k.updated_at)}</td>
                    <td className={k.last_sync_at ? undefined : "muted"}>{k.last_sync_at ? when(k.last_sync_at) : "Never"}</td>
                    <td>
                      <input type="checkbox" className="row-check" aria-label={`Select ${k.name}`}
                        checked={chosen.has(k.kb_id)} onChange={() => tick(k)} />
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
