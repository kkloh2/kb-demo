import { useCallback, useState, type FormEvent, type ReactNode } from "react";
import { businessDomainMembersPath, MANAGE, updateBusinessDomain, type BusinessDomain } from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { Alert, when, type Message } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { CheckIcon, ChevronIcon, DatabaseIcon, EditIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { TextArea } from "../../components/TextArea";
import { UsersPanel } from "../../components/UsersPanel";
import { timeAgo } from "../../lib/time";
import { DpDetail } from "./DpDetail";
import { BusinessDomainProducts } from "./BusinessDomainProducts";
import { MarketplacePanels } from "../marketplace/ListingPanels";

type Tab = "products" | "users" | "settings";
type Setting = "name" | "description";

/** One business domain, like a space: the data products connected to it (its owners and administrators connect them; the eye
 *  opens one; they're created on the Product Dashboard), and for its owners and administrators who it's shared with
 *  and its settings (name, description; deleting it). Shared on its own: its roles give nothing on its data products. */
export function BusinessDomainDetail({ token, domain, notice, error, onClearMessage, onBack, onChanged, onSaved,
  onDelete, onSessionEnded }: {
  token: string;
  domain: BusinessDomain;
  notice: Message | null;
  error: string | null;
  onClearMessage: () => void;
  onBack: () => void;
  onChanged: () => void; // back from a data product, or one connected or disconnected: refresh the count
  onSaved: (d: BusinessDomain) => void;
  onDelete: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const canManage = domain.permissions.includes(MANAGE);
  const [tab, setTab] = useState<Tab>("products");
  const [openId, setOpenId] = useState<string | null>(null); // a data product shown, from the list
  const back = useCallback(() => { setOpenId(null); onChanged(); }, [onChanged]);
  const tabs: { key: Tab; label: string }[] = [
    { key: "products", label: "Data products" },
    ...(canManage ? [{ key: "users" as Tab, label: "Users & Groups" }, { key: "settings" as Tab, label: "Settings" }] : []),
  ];

  if (openId)
    return <DpDetail key={openId} token={token} dpId={openId} back={domain.name} onBack={back} onGone={back} onDeleted={back}
      onSessionEnded={onSessionEnded} />;

  return (
    <div className="page">
      <button type="button" className="back-link" onClick={onBack}>
        <ChevronIcon dir="left" />
        All business domains
      </button>

      <header className="detail-head">
        <div className="page-head">
          <span className="detail-head__icon" aria-hidden="true">
            <DatabaseIcon />
          </span>
          <h1 className="page__title">{domain.name}</h1>
        </div>
        {domain.description && <p className="detail-head__desc">{domain.description}</p>}
        <p className="detail-head__meta">
          <span>{domain.products === 1 ? "1 data product" : `${domain.products} data products`}</span>
          <span>Updated {timeAgo(domain.updated_at)}</span>
        </p>
      </header>

      <Alert onClose={onClearMessage}>{error}</Alert>
      <Alert tone={notice?.tone} onClose={onClearMessage}>{notice?.text}</Alert>

      <div className="tabs" role="tablist" aria-label="Business domain">
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" id={`domain-tab-${t.key}`} aria-selected={tab === t.key}
            aria-controls={`domain-panel-${t.key}`} className="tab" onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`domain-panel-${tab}`} aria-labelledby={`domain-tab-${tab}`}>
        {tab === "products" && (
          <BusinessDomainProducts token={token} domain={domain} onOpen={setOpenId} onChanged={onChanged}
            onSessionEnded={onSessionEnded} />
        )}
        {tab === "users" && canManage && (
          <UsersPanel token={token} path={businessDomainMembersPath(domain.id)} what="business domain" onSessionEnded={onSessionEnded} />
        )}
        {tab === "settings" && canManage && (
          <DomainSettings token={token} domain={domain} onSaved={onSaved} onDelete={onDelete} onSessionEnded={onSessionEnded} />
        )}
      </div>
    </div>
  );
}

/** General settings, each changed in its own pop-up, and deleting the business domain (its data products stay). */
function DomainSettings({ token, domain, onSaved, onDelete, onSessionEnded }: {
  token: string;
  domain: BusinessDomain;
  onSaved: (d: BusinessDomain) => void;
  onDelete: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const [editing, setEditing] = useState<Setting | null>(null);
  const rows: { key: Setting | null; label: string; value: ReactNode }[] = [
    { key: "name", label: "Name", value: domain.name },
    { key: "description", label: "Description", value: domain.description || <span className="muted">Not set</span> },
    { key: null, label: "Business domain ID", value: domain.id },
    { key: null, label: "Created", value: `${when(domain.created_at)}${domain.created_by ? ` by ${domain.created_by}` : ""}` },
    { key: null, label: "Last updated", value: `${when(domain.updated_at)}${domain.updated_by ? ` by ${domain.updated_by}` : ""}` },
  ];

  return (
    <>
      <section className="panel" aria-labelledby="domain-general-title">
        <div className="panel__head">
          <h2 id="domain-general-title" className="panel__title">
            General
          </h2>
          <button type="button" className="btn-danger" onClick={onDelete}>
            <TrashIcon />
            Delete business domain
          </button>
        </div>
        <table className="data-table data-table--fields">
          <colgroup>
            <col style={{ width: "34%" }} />
            <col />
            <col style={{ width: "64px" }} />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Setting</th>
              <th scope="col">Value</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}>
                <td className="truncate">{r.label}</td>
                <td className="truncate">{r.value}</td>
                <td className="row-actions">
                  {r.key ? (
                    <button type="button" className="row-btn" aria-label={`Edit ${r.label.toLowerCase()}`}
                      onClick={() => setEditing(r.key)}>
                      <EditIcon />
                    </button>
                  ) : (
                    <span className="row-btn row-btn--spacer" aria-hidden="true" />
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <Modal open={editing !== null} title={editing === "name" ? "Edit name" : "Edit description"} onClose={() => setEditing(null)}>
        {editing && (
          <EditDomainSetting token={token} domain={domain} setting={editing} onCancel={() => setEditing(null)}
            onSaved={(d) => { setEditing(null); onSaved(d); }} onSessionEnded={onSessionEnded} />
        )}
      </Modal>

      <MarketplacePanels token={token} kind="DATA" itemId={domain.id} name={domain.name} onSessionEnded={onSessionEnded} />
    </>
  );
}

/** The pop-up form for one setting (Cancel / Save); saves just that. */
function EditDomainSetting({ token, domain, setting, onCancel, onSaved, onSessionEnded }: {
  token: string;
  domain: BusinessDomain;
  setting: Setting;
  onCancel: () => void;
  onSaved: (d: BusinessDomain) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [name, setName] = useState(domain.name);
  const [description, setDescription] = useState(domain.description);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const changed = setting === "name" ? name.trim() !== domain.name : description.trim() !== domain.description;

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      onSaved(await updateBusinessDomain(token, domain.id, setting === "name" ? { name: name.trim() } : { description: description.trim() }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't save.");
      setSaving(false);
    }
  }

  return (
    <Form onSubmit={save}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-grid form-grid--single">
          {setting === "name" ? (
            <label className="form-field">
              <span>Name</span>
              <input name="name" value={name} required maxLength={256} autoFocus onChange={(e) => setName(e.target.value)} />
              <FieldError name="name" />
            </label>
          ) : (
            <label className="form-field">
              <span>Description</span>
              <TextArea name="description" value={description} autoFocus onChange={(e) => setDescription(e.target.value)} />
            </label>
          )}
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={saving || !changed}>
          <CheckIcon />
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
    </Form>
  );
}
