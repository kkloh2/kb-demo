import { useState } from "react";
import { cancelSubscription, mySubscriptions, resubmitSubscription, type MySubscription } from "../../api/marketplace";
import { Alert, Confirm, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { CloseIcon, EditIcon, EyeIcon, SearchIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SideSheet } from "../../components/SideSheet";
import { SortHeader } from "../../components/Sort";
import type { ModulePageProps } from "../../layouts/AppShell";
import "../../styles/kb.css";
import { SubscribeForm } from "./CatalogPages";
import { END_REASON, SubscriptionPill } from "./pills";

const COLUMNS = { name: {}, catalog: {}, status: {}, requested: { desc: true } };
const SHORT_CATALOG = { DATA: "Data products", KNOWLEDGE: "Knowledge products" } as const;
const CANCELLABLE = ["PENDING", "CHANGES_REQUESTED", "APPROVED"];

/** Marketplace: the person's subscriptions (requested, active and ended), newest first. One opens in a side sheet;
 *  one back for changes is resubmitted with a new reason; an open one is cancelled. */
export function MySubscriptionsPage({ token, onSessionEnded }: ModulePageProps) {
  const [notice, setNotice] = useState<Message | null>(null);
  const [viewing, setViewing] = useState<MySubscription | null>(null);
  const [resubmitting, setResubmitting] = useState<MySubscription | null>(null);
  const [cancelling, setCancelling] = useState<MySubscription | null>(null);
  const [refresh, setRefresh] = useState(0);
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => mySubscriptions(token, p), COLUMNS, { key: "requested", dir: "desc" }, fail, { refresh });
  const { rows, sort, toggle, pager } = list;
  const done = (text: string) => { setNotice(success(text)); setRefresh((n) => n + 1); };
  const name = (s: MySubscription) => s.name || "Deleted item";

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">My Subscriptions</h1>
      </div>
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <section className="panel" aria-label="My subscriptions">
        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
              placeholder="Search subscriptions" aria-label="Search subscriptions" />
          </label>
        </div>
        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading subscriptions…</p>
        ) : list.total === 0 ? (
          <p className="admin-message">{list.searching ? "Nothing matches." : "No subscriptions yet."}</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "180px" }} />
                <col style={{ width: "170px" }} />
                <col style={{ width: "150px" }} />
                <col style={{ width: "120px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Catalog" sortKey="catalog" sort={sort} onSort={toggle} />
                  <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                  <SortHeader label="Requested" sortKey="requested" sort={sort} onSort={toggle} />
                  <th scope="col">
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.id} className={viewing?.id === s.id ? "row--selected" : undefined}>
                    <td className={s.name ? "truncate" : "truncate muted"}>{name(s)}</td>
                    <td className="truncate">{SHORT_CATALOG[s.kind]}</td>
                    <td>
                      <SubscriptionPill status={s.status} />
                    </td>
                    <td>{day(s.requested_at)}</td>
                    <td className="row-actions">
                      <button type="button" className="row-btn" aria-label={`View the subscription to ${name(s)}`}
                        onClick={() => setViewing(s)}>
                        <EyeIcon />
                      </button>
                      <button type="button" className="row-btn" aria-label={`Resubmit the subscription to ${name(s)}`}
                        disabled={s.status !== "CHANGES_REQUESTED"} onClick={() => { setNotice(null); setResubmitting(s); }}>
                        <EditIcon />
                      </button>
                      <button type="button" className="row-btn" aria-label={`Cancel the subscription to ${name(s)}`}
                        disabled={!CANCELLABLE.includes(s.status)} onClick={() => { setNotice(null); setCancelling(s); }}>
                        <CloseIcon />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </section>

      {viewing && (
        <SideSheet title={name(viewing)} onClose={() => setViewing(null)}>
          <div className="dp-columns">
            <table className="data-table data-table--fields">
              <colgroup>
                <col style={{ width: "38%" }} />
                <col />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Field</th>
                  <th scope="col">Value</th>
                </tr>
              </thead>
              <tbody>
                <tr><td>Catalog</td><td>{viewing.catalog}</td></tr>
                <tr><td>Version</td><td>{viewing.version || "—"}</td></tr>
                <tr><td>Status</td><td><SubscriptionPill status={viewing.status} /></td></tr>
                <tr><td>Reason</td><td>{viewing.reason}</td></tr>
                <tr><td>Requested</td><td>{when(viewing.requested_at)}</td></tr>
                <tr><td>Decided</td><td className={viewing.decided_at ? undefined : "muted"}>{when(viewing.decided_at)}</td></tr>
                <tr><td>Comment</td><td className={viewing.comment ? undefined : "muted"}>{viewing.comment || "—"}</td></tr>
                {viewing.ended_at && (
                  <>
                    <tr><td>Ended</td><td>{when(viewing.ended_at)}</td></tr>
                    <tr><td>Why</td><td>{viewing.end_reason ? END_REASON[viewing.end_reason] : "—"}</td></tr>
                  </>
                )}
              </tbody>
            </table>
          </div>
        </SideSheet>
      )}

      <Modal open={resubmitting !== null} title={resubmitting ? `Resubmit: ${name(resubmitting)}` : ""}
        onClose={() => setResubmitting(null)}>
        {resubmitting && (
          <>
            <SubscribeForm token={token} listingId={resubmitting.listing_id} initial={resubmitting.reason} note={resubmitting.comment}
              send={(reason) => resubmitSubscription(token, resubmitting.id, reason)} onCancel={() => setResubmitting(null)}
              onSessionEnded={onSessionEnded}
              onDone={() => { const n = name(resubmitting); setResubmitting(null); done(`Resubmitted your subscription to ${n}.`); }} />
          </>
        )}
      </Modal>

      <Modal open={cancelling !== null} title="Cancel subscription" onClose={() => setCancelling(null)}>
        {cancelling && (
          <Confirm
            message={<>Cancel your subscription to <strong>{name(cancelling)}</strong>?</>}
            confirmLabel="Cancel subscription"
            cancelLabel="Keep it"
            busyLabel="Cancelling…"
            icon={<CloseIcon />}
            onCancel={() => setCancelling(null)}
            onConfirm={async () => {
              await cancelSubscription(token, cancelling.id);
              const n = name(cancelling);
              setCancelling(null);
              done(`Cancelled your subscription to ${n}.`);
            }}
          />
        )}
      </Modal>
    </div>
  );
}

/** "14 Dec 2026"; "—" when not set. */
function day(iso: string | null) {
  if (!iso) return "—";
  return new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
    .toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}
