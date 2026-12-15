import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../../api/http";
import {
  CATALOG_LABEL, getListingState, listSubscribers, publishVersion, revokeSubscription, unpublish, withdrawVersion,
  type CatalogKind, type ListingState, type ListingVersion, type Subscriber,
} from "../../api/marketplace";
import { Alert, Confirm, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { BlockIcon, CloseIcon, SearchIcon, SendIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";
import { TextArea } from "../../components/TextArea";
import "../../styles/spaces.css";
import { ListingPill, SubscriptionPill, VersionPill } from "./pills";

const OPEN_VERSION = ["PENDING", "CHANGES_REQUESTED"];

/** "14 Dec 2026"; "—" when not set. */
const day = (iso: string | null) =>
  iso ? new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
    .toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";

/** For a space's or business domain's owners (in its Settings): its Marketplace listing (publish a version, withdraw
 *  one waiting, unpublish) and its subscribers (revoke). */
export function MarketplacePanels({ token, kind, itemId, name, onSessionEnded }: {
  token: string;
  kind: CatalogKind;
  itemId: string;
  name: string;
  onSessionEnded: (m: string) => void;
}) {
  const [state, setState] = useState<ListingState | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const [publishing, setPublishing] = useState(false);
  const [unpublishing, setUnpublishing] = useState(false);
  const [withdrawing, setWithdrawing] = useState<ListingVersion | null>(null);
  const [refresh, setRefresh] = useState(0);
  const { error, fail } = useErrors(onSessionEnded);
  const load = useCallback(() => { getListingState(token, kind, itemId).then(setState).catch(fail); }, [token, kind, itemId, fail]);
  useEffect(load, [load, refresh]);
  const done = (text: string) => { setNotice(success(text)); setRefresh((n) => n + 1); };

  const waiting = state?.versions.find((v) => OPEN_VERSION.includes(v.status)) ?? null;
  const back = waiting?.status === "CHANGES_REQUESTED" ? waiting : null;
  const rows: [string, React.ReactNode][] = state ? [
    ["Status", <ListingPill status={state.status} />],
    ["Catalog", CATALOG_LABEL[kind]],
    ["Live version", state.live_version ?? <span className="muted">—</span>],
    ["Published", state.published_at && state.status === "PUBLISHED" ? when(state.published_at) : <span className="muted">—</span>],
    ["Subscribers", state.subscribers],
  ] : [];

  return (
    <>
      <section className="panel" aria-labelledby="mkt-listing-title">
        <div className="panel__head">
          <h2 id="mkt-listing-title" className="panel__title">Marketplace</h2>
          <div className="panel__actions">
            <button type="button" className="btn-danger" disabled={state?.status !== "PUBLISHED"}
              onClick={() => { setNotice(null); setUnpublishing(true); }}>
              <BlockIcon />
              Unpublish
            </button>
            <button type="button" className="btn-primary" disabled={!state || waiting?.status === "PENDING"}
              onClick={() => { setNotice(null); setPublishing(true); }}>
              <SendIcon />
              {back ? "Resubmit version" : "Publish new version"}
            </button>
          </div>
        </div>
        <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>
        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : state === null ? (
          <p className="admin-message">Loading…</p>
        ) : (
          <table className="data-table data-table--fields">
            <colgroup>
              <col style={{ width: "34%" }} />
              <col />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Field</th>
                <th scope="col">Value</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(([label, value]) => (
                <tr key={label}>
                  <td>{label}</td>
                  <td>{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      {state && state.versions.length > 0 && (
        <section className="panel" aria-labelledby="mkt-versions-title">
          <div className="panel__head">
            <h2 id="mkt-versions-title" className="panel__title">Marketplace versions</h2>
          </div>
          <table className="data-table">
            <colgroup>
              <col style={{ width: "110px" }} />
              <col style={{ width: "170px" }} />
              <col />
              <col style={{ width: "130px" }} />
              <col style={{ width: "130px" }} />
              <col style={{ width: "64px" }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Version</th>
                <th scope="col">Status</th>
                <th scope="col">What changed</th>
                <th scope="col">Submitted</th>
                <th scope="col">Decided</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {state.versions.map((v) => (
                <tr key={v.id}>
                  <td className="truncate">{v.version}</td>
                  <td>
                    <VersionPill status={v.status} />
                  </td>
                  <td className={v.notes ? "truncate" : "muted"}>{v.notes || "—"}</td>
                  <td>{day(v.submitted_at)}</td>
                  <td className={v.decided_at ? undefined : "muted"}>{day(v.decided_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Withdraw version ${v.version}`}
                      disabled={!OPEN_VERSION.includes(v.status)} onClick={() => { setNotice(null); setWithdrawing(v); }}>
                      <CloseIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {state && state.status !== "NEVER" && (
        <SubscribersPanel token={token} kind={kind} itemId={itemId} refresh={refresh} onRevoked={done} onSessionEnded={onSessionEnded} />
      )}

      <Modal open={publishing} title={back ? `Resubmit version ${back.version}` : "Publish new version"} onClose={() => setPublishing(false)}>
        {publishing && (
          <PublishForm token={token} kind={kind} itemId={itemId} back={back} onCancel={() => setPublishing(false)}
            onSessionEnded={onSessionEnded}
            onDone={(v) => { setPublishing(false); done(`Sent ${name} ${v} for approval.`); }} />
        )}
      </Modal>
      <Modal open={unpublishing} title="Unpublish" onClose={() => setUnpublishing(false)}>
        {unpublishing && (
          <Confirm
            message={<>Unpublish <strong>{name}</strong>? It leaves the {CATALOG_LABEL[kind]}, and every subscription ends.</>}
            confirmLabel="Unpublish"
            busyLabel="Unpublishing…"
            icon={<BlockIcon />}
            onCancel={() => setUnpublishing(false)}
            onConfirm={async () => {
              await unpublish(token, kind, itemId);
              setUnpublishing(false);
              done(`Unpublished ${name}.`);
            }}
          />
        )}
      </Modal>
      <Modal open={withdrawing !== null} title="Withdraw version" onClose={() => setWithdrawing(null)}>
        {withdrawing && (
          <Confirm
            message={<>Withdraw version <strong>{withdrawing.version}</strong>? It won't be decided.</>}
            confirmLabel="Withdraw"
            busyLabel="Withdrawing…"
            icon={<CloseIcon />}
            onCancel={() => setWithdrawing(null)}
            onConfirm={async () => {
              await withdrawVersion(token, kind, itemId, withdrawing.id);
              const v = withdrawing.version;
              setWithdrawing(null);
              done(`Withdrew version ${v}.`);
            }}
          />
        )}
      </Modal>
    </>
  );
}

/** A version's number and what changed; the Admin group approves it on the Approvals page. */
function PublishForm({ token, kind, itemId, back, onCancel, onDone, onSessionEnded }: {
  token: string;
  kind: CatalogKind;
  itemId: string;
  back: ListingVersion | null;
  onCancel: () => void;
  onDone: (version: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [version, setVersion] = useState(back?.version ?? "");
  const [notes, setNotes] = useState(back?.notes ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const v = await publishVersion(token, kind, itemId, { version: version.trim(), notes: notes.trim() });
      onDone(v.version);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't send it.");
      setBusy(false);
    }
  }

  return (
    <Form onSubmit={submit}>
      <div className="modal__body">
        {back?.comment && <Alert tone="info">{back.comment}</Alert>}
        <Alert>{error}</Alert>
        <div className="form-grid form-grid--single">
          <label className="form-field">
            <span>Version</span>
            <input name="version" value={version} required maxLength={64} autoFocus onChange={(e) => setVersion(e.target.value)} />
            <FieldError name="version" />
          </label>
          <label className="form-field">
            <span>What changed</span>
            <TextArea name="notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
          </label>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          <SendIcon />
          {busy ? "Sending…" : "Send for approval"}
        </button>
      </div>
    </Form>
  );
}

const SUB_COLUMNS = { name: {}, status: {}, requested: { desc: true }, decided: { desc: true } };

/** Who subscribed (paged, searched and sorted on the server); an active subscription can be revoked. */
function SubscribersPanel({ token, kind, itemId, refresh, onRevoked, onSessionEnded }: {
  token: string;
  kind: CatalogKind;
  itemId: string;
  refresh: number;
  onRevoked: (text: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [revoking, setRevoking] = useState<Subscriber | null>(null);
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => listSubscribers(token, kind, itemId, p), SUB_COLUMNS, { key: "requested", dir: "desc" }, fail,
    { refresh });
  const { rows, sort, toggle, pager } = list;

  return (
    <section className="panel" aria-labelledby="mkt-subscribers-title">
      <div className="panel__head">
        <h2 id="mkt-subscribers-title" className="panel__title">Subscribers</h2>
      </div>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading subscribers…</p>
      ) : (
        <>
          <div className="toolbar">
            <label className="search">
              <SearchIcon />
              <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
                placeholder="Search subscribers" aria-label="Search subscribers" />
            </label>
          </div>
          {list.total === 0 ? (
            <p className="admin-message">{list.searching ? "Nothing matches." : "No subscribers yet."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col style={{ width: "20%" }} />
                  <col />
                  <col style={{ width: "170px" }} />
                  <col style={{ width: "148px" }} />
                  <col style={{ width: "130px" }} />
                  <col style={{ width: "64px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <SortHeader label="Subscriber" sortKey="name" sort={sort} onSort={toggle} />
                    <th scope="col">Reason</th>
                    <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                    <SortHeader label="Requested" sortKey="requested" sort={sort} onSort={toggle} />
                    <SortHeader label="Decided" sortKey="decided" sort={sort} onSort={toggle} />
                    <th scope="col">
                      <span className="visually-hidden">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((s) => (
                    <tr key={s.id}>
                      <td className="truncate">{s.name}</td>
                      <td className="truncate">{s.reason}</td>
                      <td>
                        <SubscriptionPill status={s.status} />
                      </td>
                      <td>{day(s.requested_at)}</td>
                      <td className={s.decided_at ? undefined : "muted"}>{day(s.decided_at)}</td>
                      <td className="row-actions">
                        <button type="button" className="row-btn" aria-label={`Revoke ${s.name}'s subscription`}
                          disabled={s.status !== "APPROVED"} onClick={() => setRevoking(s)}>
                          <BlockIcon />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Pager {...pager} />
            </>
          )}
        </>
      )}
      <Modal open={revoking !== null} title="Revoke subscription" onClose={() => setRevoking(null)}>
        {revoking && (
          <Confirm
            message={<>Revoke <strong>{revoking.name}</strong>'s subscription? They'll be told it ended.</>}
            confirmLabel="Revoke"
            busyLabel="Revoking…"
            icon={<BlockIcon />}
            onCancel={() => setRevoking(null)}
            onConfirm={async () => {
              await revokeSubscription(token, kind, itemId, revoking.id);
              const n = revoking.name;
              setRevoking(null);
              onRevoked(`Revoked ${n}'s subscription.`);
            }}
          />
        )}
      </Modal>
    </section>
  );
}
