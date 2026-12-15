import { useEffect, useState, type ReactNode } from "react";
import { deleteDp, dpMembersPath, getDp, MANAGE, type DpDetail as Dp } from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { Alert, Confirm, success, type Message } from "../../components/common";
import { ChevronIcon, DatabaseIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { UsersPanel } from "../../components/UsersPanel";
import { ContractTab } from "./ContractTab";
import { DpSettings } from "./DpSettings";

type Tab = "spec" | "input" | "output" | "users" | "settings";

/** One data product, like a knowledge base: its Product specification (from the product contract), its Input
 *  and Output contracts (a port's contract and one of its tables at a time, with the table's columns),
 * and for its owners and administrators who it's shared with. Shared on its own: its
 *  domain's roles give nothing here. `back` names where the back link goes. */
export function DpDetail({ token, dpId, back, onBack, onGone, onDeleted, onSessionEnded }: {
  token: string;
  dpId: string;
  back: string;
  onBack: () => void;
  onGone: () => void; // it no longer exists, or isn't shared with them any more
  onDeleted: (name: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [dp, setDp] = useState<Dp | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>("spec");
  const [notice, setNotice] = useState<Message | null>(null);
  const [deleting, setDeleting] = useState(false);

  useEffect(() => {
    let live = true;
    getDp(token, dpId)
      .then((d) => live && (setDp(d), setError(null)))
      .catch((e) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
        else if (e instanceof ApiError && (e.status === 404 || e.status === 403)) onGone();
        else setError(e instanceof Error ? e.message : "Couldn't load the data product.");
      });
    return () => {
      live = false;
    };
  }, [token, dpId, onGone, onSessionEnded]);

  const manage = !!dp?.permissions.includes(MANAGE);
  const tabs: { key: Tab; label: string }[] = [
    { key: "spec", label: "Product specification" },
    { key: "input", label: "Input contract" },
    { key: "output", label: "Output contract" },
    ...(manage ? [{ key: "users" as Tab, label: "Users & Groups" }, { key: "settings" as Tab, label: "Settings" }] : []),
  ];

  return (
    <div className="page">
      <button type="button" className="back-link" onClick={onBack}>
        <ChevronIcon dir="left" />
        {back}
      </button>

      {!dp ? (
        error ? <Alert>{error}</Alert> : <p className="admin-message">Loading…</p>
      ) : (
        <>
          <header className="detail-head">
            <div className="page-head">
              <span className="detail-head__icon" aria-hidden="true">
                <DatabaseIcon />
              </span>
              <h1 className="page__title">{dp.name}</h1>
            </div>
            {dp.description && <p className="detail-head__desc">{dp.description}</p>}
            <p className="detail-head__meta">
              {dp.product_domain && (
                <>
                  <span>{dp.product_domain}</span>
                  <span aria-hidden="true">·</span>
                </>
              )}
              <span>{dp.tables === 1 ? "1 table" : `${dp.tables} tables`}</span>
            </p>
          </header>

          <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

          <div className="tabs" role="tablist" aria-label="Data product">
            {tabs.map((t) => (
              <button key={t.key} type="button" role="tab" id={`dp-tab-${t.key}`} aria-selected={tab === t.key}
                aria-controls={`dp-panel-${t.key}`} className="tab" onClick={() => setTab(t.key)}>
                {t.label}
              </button>
            ))}
          </div>

          <div role="tabpanel" id={`dp-panel-${tab}`} aria-labelledby={`dp-tab-${tab}`}>
            {tab === "spec" && <SpecificationTab dp={dp} />}
            {tab === "input" && <ContractTab key="input" token={token} dp={dp} kind="INPUT" onSessionEnded={onSessionEnded} />}
            {tab === "output" && <ContractTab key="output" token={token} dp={dp} kind="OUTPUT" onSessionEnded={onSessionEnded} />}
            {tab === "users" && manage && (
              <UsersPanel token={token} path={dpMembersPath(dp.id)} what="data product" onSessionEnded={onSessionEnded} />
            )}
            {tab === "settings" && manage && (
              <DpSettings token={token} dp={dp} onSessionEnded={onSessionEnded} onDelete={() => setDeleting(true)}
                onSaved={(d) => { setDp(d); setNotice(success("Saved.")); }} />
            )}
          </div>
          <Modal open={deleting} title="Delete data product" onClose={() => setDeleting(false)}>
            {deleting && (
              <Confirm
                message={<>Delete <strong>{dp.name}</strong>? It disappears for everyone. It's kept on record.</>}
                confirmLabel="Delete"
                busyLabel="Deleting…"
                icon={<TrashIcon />}
                onCancel={() => setDeleting(false)}
                onConfirm={async () => {
                  await deleteDp(token, dp.id);
                  onDeleted(dp.name);
                }}
              />
            )}
          </Modal>
        </>
      )}
    </div>
  );
}

const notSet = <span className="muted">Not set</span>;

const list = (items: string[]) =>
  items.length ? (
    <ul className="dp-list">
      {items.map((x, i) => <li key={`${x}:${i}`}>{x}</li>)}
    </ul>
  ) : notSet;

/** Field | Value rows (Specification, and a table of the data contract). */
function FieldTable({ rows }: { rows: { label: string; value: ReactNode }[] }) {
  return (
    <table className="data-table data-table--wrap data-table--fields">
      <colgroup>
        <col style={{ width: "28%" }} />
        <col />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Field</th>
          <th scope="col">Value</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.label}>
            <td>{r.label}</td>
            <td>{r.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const who = (m: { name: string; lan_id: string }) => m.name || m.lan_id;
const isWeb = (url: string) => /^https?:\/\//i.test(url);

/** A titled panel of a list from the product contract; says so when the contract has none. */
function ListPanel({ id, title, empty, children }: { id: string; title: string; empty: boolean; children: ReactNode }) {
  return (
    <section className="panel" aria-labelledby={id}>
      <div className="panel__head">
        <h2 id={id} className="panel__title">
          {title}
        </h2>
      </div>
      {empty ? <p className="admin-message">None in the product contract.</p> : children}
    </section>
  );
}

/** From the product contract (ODPS): its fields; then authoritative definitions, team members and
 *  custom properties, each in its own table. */
function SpecificationTab({ dp }: { dp: Dp }) {
  const s = dp.specification;
  const text = (v: string) => v || notSet;
  return (
    <>
      <section className="panel" aria-label="Product specification">
        <FieldTable rows={[
          { label: "Name", value: text(s.name) },
          { label: "Version", value: text(s.version) },
          { label: "Status", value: text(s.status) },
          { label: "Domain", value: text(s.domain) },
          { label: "Tenant", value: text(s.tenant) },
          {
            label: "Tags",
            value: s.tags.length ? (
              <span className="dp-tags">
                {s.tags.map((t) => <span key={t} className="pill pill--muted">{t}</span>)}
              </span>
            ) : notSet,
          },
          ...(s.description.length
            ? s.description.map((d) => ({ label: d.label, value: d.text }))
            : [{ label: "Description", value: notSet }]),
          { label: "Input ports", value: list(s.input_ports) },
          { label: "Output ports", value: list(s.output_ports) },
          { label: "Team", value: text(s.team_name) },
        ]} />
      </section>

      <ListPanel id="dp-defs-title" title="Authoritative definitions" empty={!s.authoritative_definitions.length}>
        <table className="data-table data-table--wrap">
          <colgroup>
            <col style={{ width: "20%" }} />
            <col style={{ width: "40%" }} />
            <col />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Type</th>
              <th scope="col">URL</th>
              <th scope="col">Description</th>
            </tr>
          </thead>
          <tbody>
            {s.authoritative_definitions.map((d, i) => (
              <tr key={`${d.url}:${i}`}>
                <td className={d.type ? undefined : "muted"}>{d.type || "—"}</td>
                <td>{isWeb(d.url) ? <a href={d.url} target="_blank" rel="noreferrer">{d.url}</a> : d.url || "—"}</td>
                <td className={d.description ? undefined : "muted"}>{d.description || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ListPanel>

      <ListPanel id="dp-team-title" title="Team members" empty={!s.members.length}>
        <table className="data-table">
          <colgroup>
            <col />
            <col style={{ width: "28%" }} />
            <col style={{ width: "28%" }} />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Name</th>
              <th scope="col">LAN ID</th>
              <th scope="col">Role</th>
            </tr>
          </thead>
          <tbody>
            {s.members.map((m, i) => (
              <tr key={`${m.lan_id}:${i}`}>
                <td className="truncate">{who(m)}</td>
                <td className={m.lan_id ? "truncate" : "truncate muted"}>{m.lan_id || "—"}</td>
                <td className={m.role ? "truncate" : "truncate muted"}>{m.role || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ListPanel>

      <ListPanel id="dp-props-title" title="Custom properties" empty={!s.custom_properties.length}>
        <table className="data-table data-table--wrap">
          <colgroup>
            <col style={{ width: "24%" }} />
            <col />
            <col style={{ width: "30%" }} />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Property</th>
              <th scope="col">Value</th>
              <th scope="col">Description</th>
            </tr>
          </thead>
          <tbody>
            {s.custom_properties.map((p, i) => (
              <tr key={`${p.property}:${i}`}>
                <td>{p.property}</td>
                <td className={p.value ? undefined : "muted"}>{p.value || "—"}</td>
                <td className={p.description ? undefined : "muted"}>{p.description || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </ListPanel>
    </>
  );
}
