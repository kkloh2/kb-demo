import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../../api/http";
import {
  CATALOG_LABEL, getCatalogItem, listCatalog, subscribe, type CatalogDetail, type CatalogItem, type CatalogKind,
} from "../../api/marketplace";
import { Alert, ErrorMessage, success, useErrors, warn, type Message } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { BookIcon, ChevronIcon, DatabaseIcon, SearchIcon, SendIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { Select } from "../../components/Select";
import { TextArea } from "../../components/TextArea";
import type { ModulePageProps } from "../../layouts/AppShell";
import "../../styles/kb.css";
import { score, SubscriptionPill } from "./pills";

/** The quality bar's colour: good (90+), fair (75+), poor. */
const tone = (q: number) => (q >= 90 ? "ok" : q >= 75 ? "warn" : "bad");

/** "14 Dec 2026" in the viewer's time zone. */
const day = (iso: string | null) =>
  iso ? new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`)
    .toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" }) : "—";

const OPEN = ["PENDING", "CHANGES_REQUESTED", "APPROVED"];

/** Marketplace: the data products people can find and subscribe to (published business domains). */
export const DataProductCatalogPage = (p: ModulePageProps) => <CatalogPage {...p} kind="DATA" />;

/** Marketplace: the knowledge products people can find and subscribe to (published spaces). */
export const KnowledgeProductCatalogPage = (p: ModulePageProps) => <CatalogPage {...p} kind="KNOWLEDGE" />;

/** A catalog: its published listings as cards (paged, searched and sorted on the server); a card opens one. */
function CatalogPage({ token, onSessionEnded, kind }: ModulePageProps & { kind: CatalogKind }) {
  const [open, setOpen] = useState<CatalogItem | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);
  const columns = { name: {}, version: {}, published: { desc: true }, subscribers: { desc: true }, quality: { desc: true } };
  const list = useServerList((p) => listCatalog(token, kind, p), columns, { key: "name", dir: "asc" }, fail, { open: open?.id ?? null });
  const { rows, sort, pager } = list;
  const back = useCallback(() => setOpen(null), []);
  const gone = useCallback(() => { setOpen(null); setNotice(warn("That's no longer in the Marketplace.")); }, []);
  const title = CATALOG_LABEL[kind];

  if (open)
    return <CatalogItemPage key={open.id} token={token} item={open} onBack={back} onGone={gone} onSessionEnded={onSessionEnded} />;

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">{title}</h1>
      </div>
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="toolbar toolbar--bare">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
            placeholder={`Search ${kind === "DATA" ? "data" : "knowledge"} products`} aria-label={`Search ${title}`} />
        </label>
        <label className="filter">
          <span className="visually-hidden">Sort by</span>
          <Select value={`${sort.key}:${sort.dir}`} onChange={(e) => {
            const [key, dir] = e.target.value.split(":") as [keyof typeof columns, "asc" | "desc"];
            list.sortBy(key, dir);
          }}>
            <option value="name:asc">Name</option>
            <option value="subscribers:desc">Most subscribed</option>
            <option value="published:desc">Newest</option>
            {kind === "DATA" && <option value="quality:desc">Highest quality</option>}
          </Select>
        </label>
      </div>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading the catalog…</p>
      ) : list.total === 0 ? (
        <section className="panel"><p className="admin-message">{list.searching ? "Nothing matches." : "Nothing in the catalog yet."}</p></section>
      ) : (
        <>
          <ul className="card-grid" aria-label={title}>
            {rows.map((c) => (
              <li key={c.id}>
                <button type="button" className="product-card" onClick={() => { setNotice(null); setOpen(c); }}>
                  <span className="product-card__head">
                    <span className="product-card__icon" aria-hidden="true">{kind === "DATA" ? <DatabaseIcon /> : <BookIcon />}</span>
                    <span className="product-card__titles">
                      <span className="product-card__name">{c.name}</span>
                      <span className="product-card__meta">v{c.version} · {day(c.published_at)}</span>
                    </span>
                    {c.my_subscription && OPEN.includes(c.my_subscription.status) && <SubscriptionPill status={c.my_subscription.status} />}
                  </span>
                  <span className={c.description ? "product-card__desc" : "product-card__desc muted"}>{c.description || "No description."}</span>
                  <span className="product-card__foot">
                    {kind === "DATA" && (c.quality == null ? (
                      <span className="product-card__quality product-card__quality--none">Quality not checked yet</span>
                    ) : (
                      <span className="product-card__quality">
                        <span className="product-card__quality-row"><span>Quality score</span><strong>{score(c.quality)}</strong></span>
                        <span className="meter"><span className={`meter__bar meter__bar--${tone(c.quality)}`} style={{ width: `${c.quality}%` }} /></span>
                      </span>
                    ))}
                    <span className="product-card__subs">{c.subscribers} {c.subscribers === 1 ? "subscriber" : "subscribers"}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {pager.pageCount > 1 && <Pager {...pager} />}
        </>
      )}
    </div>
  );
}

/** One listing: about it, what's inside, its versions; and subscribing (or your subscription's status). */
function CatalogItemPage({ token, item, onBack, onGone, onSessionEnded }: {
  token: string;
  item: CatalogItem;
  onBack: () => void;
  onGone: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const [d, setD] = useState<CatalogDetail | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const [subscribing, setSubscribing] = useState(false);
  const { error, fail } = useErrors(onSessionEnded);
  const load = useCallback(() => {
    getCatalogItem(token, item.id).then(setD)
      .catch((e) => (e instanceof ApiError && e.status === 404 ? onGone() : fail(e)));
  }, [token, item.id, onGone, fail]);
  useEffect(load, [load]);

  const x = d ?? item;
  const mine = x.my_subscription;
  const subscribed = mine !== null && OPEN.includes(mine.status);
  const about: [string, React.ReactNode][] = [
    ["Description", x.description || <span className="muted">Not set</span>],
    ["Owners", d ? d.owners.join(", ") || <span className="muted">None</span> : "…"],
    ["Version", x.version],
    ["Published", day(x.published_at)],
    ["Subscribers", x.subscribers],
    ...(x.kind === "DATA"
      ? [["Quality score", <span className={x.quality == null ? "muted" : undefined}>{score(x.quality)}</span>] as [string, React.ReactNode]]
      : [["Approved documents", d ? d.documents : "…"] as [string, React.ReactNode]]),
  ];

  return (
    <div className="page">
      <button type="button" className="back-link" onClick={onBack}>
        <ChevronIcon dir="left" />
        {CATALOG_LABEL[x.kind]}
      </button>
      <header className="detail-head">
        <div className="page-head">
          <span className="detail-head__icon" aria-hidden="true">
            {x.kind === "DATA" ? <DatabaseIcon /> : <BookIcon />}
          </span>
          <h1 className="page__title">{x.name}</h1>
          <div className="page-head__actions">
            {subscribed ? (
              <SubscriptionPill status={mine!.status} />
            ) : (
              <button type="button" className="btn-primary" onClick={() => { setNotice(null); setSubscribing(true); }}>
                <SendIcon />
                Subscribe
              </button>
            )}
          </div>
        </div>
        {x.description && <p className="detail-head__desc">{x.description}</p>}
        <p className="detail-head__meta">
          <span className="pill pill--ok">Published · v{x.version}</span>
          {d && d.owners.length > 0 && <span>Owned by {d.owners.join(", ")}</span>}
          <span>Published {day(x.published_at)}</span>
          <span>{x.subscribers} {x.subscribers === 1 ? "subscriber" : "subscribers"}</span>
        </p>
      </header>
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>
      {error && <ErrorMessage>{error}</ErrorMessage>}

      <section className="panel" aria-labelledby="mkt-about-title">
        <div className="panel__head">
          <h2 id="mkt-about-title" className="panel__title">About</h2>
        </div>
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
            {about.map(([label, value]) => (
              <tr key={label}>
                <td>{label}</td>
                <td>{value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      {d && x.kind === "DATA" && (
        <section className="panel" aria-labelledby="mkt-products-title">
          <div className="panel__head">
            <h2 id="mkt-products-title" className="panel__title">Data products ({d.products.length})</h2>
          </div>
          {d.products.length === 0 ? (
            <p className="admin-message">No data products yet.</p>
          ) : (
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "30%" }} />
                <col style={{ width: "120px" }} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col">Domain</th>
                  <th scope="col">Tables</th>
                </tr>
              </thead>
              <tbody>
                {d.products.map((p) => (
                  <tr key={p.name}>
                    <td className="truncate">{p.name}</td>
                    <td className={p.product_domain ? "truncate" : "muted"}>{p.product_domain || "—"}</td>
                    <td>{p.tables}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      {d && x.kind === "KNOWLEDGE" && (
        <section className="panel" aria-labelledby="mkt-kbs-title">
          <div className="panel__head">
            <h2 id="mkt-kbs-title" className="panel__title">Knowledge bases ({d.knowledge_bases.length})</h2>
          </div>
          {d.knowledge_bases.length === 0 ? (
            <p className="admin-message">No knowledge bases connected.</p>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col">Name</th>
                </tr>
              </thead>
              <tbody>
                {d.knowledge_bases.map((n) => (
                  <tr key={n}>
                    <td className="truncate">{n}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      )}

      {d && (
        <section className="panel" aria-labelledby="mkt-versions-title">
          <div className="panel__head">
            <h2 id="mkt-versions-title" className="panel__title">Versions</h2>
          </div>
          <table className="data-table">
            <colgroup>
              <col style={{ width: "140px" }} />
              <col />
              <col style={{ width: "150px" }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Version</th>
                <th scope="col">What changed</th>
                <th scope="col">Approved</th>
              </tr>
            </thead>
            <tbody>
              {d.versions.map((v) => (
                <tr key={v.id}>
                  <td className="truncate">{v.version}</td>
                  <td className={v.notes ? undefined : "muted"}>{v.notes || "—"}</td>
                  <td>{day(v.decided_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <Modal open={subscribing} title={`Subscribe to ${x.name}`} onClose={() => setSubscribing(false)}>
        {subscribing && (
          <SubscribeForm token={token} listingId={x.id} onCancel={() => setSubscribing(false)} onSessionEnded={onSessionEnded}
            onDone={() => {
              setSubscribing(false);
              setNotice(success(`Asked the owners of ${x.name} for a subscription.`));
              load();
            }} />
        )}
      </Modal>
    </div>
  );
}

/** The reason for subscribing; the item's owners decide on the Approvals page. */
export function SubscribeForm({ token, listingId, initial = "", note, onCancel, onDone, onSessionEnded, send }: {
  token: string;
  listingId: string;
  initial?: string;
  /** e.g. why the owners asked for changes. */
  note?: string | null;
  onCancel: () => void;
  onDone: () => void;
  onSessionEnded: (m: string) => void;
  /** Instead of subscribing (e.g. resubmitting with a new reason). */
  send?: (reason: string) => Promise<unknown>;
}) {
  const [reason, setReason] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await (send ? send(reason.trim()) : subscribe(token, listingId, reason.trim()));
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't send it.");
      setBusy(false);
    }
  }

  return (
    <Form onSubmit={submit}>
      <div className="modal__body">
        {note && <Alert tone="info">{note}</Alert>}
        <Alert>{error}</Alert>
        <div className="form-grid form-grid--single">
          <label className="form-field">
            <span>Reason</span>
            <TextArea name="reason" value={reason} required autoFocus onChange={(e) => setReason(e.target.value)} />
            <FieldError name="reason" />
          </label>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          <SendIcon />
          {busy ? "Sending…" : send ? "Resubmit" : "Subscribe"}
        </button>
      </div>
    </Form>
  );
}

