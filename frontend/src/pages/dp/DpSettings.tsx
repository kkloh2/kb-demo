import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  contractFile,
  dpApprovalFile,
  listDpApprovals,
  updateDp,
  type ContractFile,
  type DpDetail as Dp,
} from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { bytes, type ApprovalFile } from "../../api/knowledgeBases";
import { Alert, useErrors, when } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { CheckIcon, DownloadIcon, EditIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { TextArea } from "../../components/TextArea";

type Setting = "name" | "description";

/** Save a downloaded file under its name. */
function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** A data product's settings, for its owners and administrators, like a knowledge base's: General (name
 *  and description changed one at a time in a pop-up; deleting it), its two contract files, and its
 *  approval evidence. The contracts and evidence are as uploaded when it was created. */
export function DpSettings({ token, dp, onSaved, onDelete, onSessionEnded }: {
  token: string;
  dp: Dp;
  onSaved: (dp: Dp) => void;
  onDelete: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const [editing, setEditing] = useState<Setting | null>(null);
  const [approvals, setApprovals] = useState<ApprovalFile[] | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  useEffect(() => {
    listDpApprovals(token, dp.id).then(setApprovals).catch(fail);
  }, [token, dp.id, fail]);

  const general: { key: Setting | null; label: string; value: ReactNode }[] = [
    { key: "name", label: "Name", value: dp.name },
    { key: "description", label: "Description", value: dp.description || <span className="muted">Not set</span> },
    { key: null, label: "Data product ID", value: dp.id },
    { key: null, label: "Domain", value: dp.product_domain || <span className="muted">Not set</span> },
    { key: null, label: "Created", value: `${when(dp.created_at)}${dp.created_by ? ` by ${dp.created_by}` : ""}` },
    { key: null, label: "Last updated", value: `${when(dp.updated_at)}${dp.updated_by ? ` by ${dp.updated_by}` : ""}` },
  ];
  const label = (c: ContractFile) =>
    c.kind === "PRODUCT" ? "Product contract" : `${c.kind === "INPUT" ? "Input" : "Output"} port ${c.port_name}`;

  return (
    <>
      {error && <Alert>{error}</Alert>}
      <section className="panel" aria-labelledby="dp-general-title">
        <div className="panel__head">
          <h2 id="dp-general-title" className="panel__title">
            General
          </h2>
          <button type="button" className="btn-danger" onClick={onDelete}>
            <TrashIcon />
            Delete data product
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
            {general.map((r) => (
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

      <section className="panel" aria-labelledby="dp-contracts-title">
        <div className="panel__head">
          <h2 id="dp-contracts-title" className="panel__title">
            Contracts
          </h2>
        </div>
        <FileTable
          rows={dp.contracts.map((c) => ({ ...c, key: c.id, kind: label(c) }))}
          onDownload={(r) => contractFile(token, dp.id, r.key).then((b) => save(b, r.file_name)).catch(fail)}
        />
      </section>

      <section className="panel" aria-labelledby="dp-evidence-title">
        <div className="panel__head">
          <h2 id="dp-evidence-title" className="panel__title">
            Approval evidence
          </h2>
        </div>
        {approvals === null ? (
          <p className="admin-message">{error ? "Couldn't load the approval evidence." : "Loading…"}</p>
        ) : approvals.length === 0 ? (
          <p className="admin-message">No approval evidence.</p>
        ) : (
          <FileTable
            rows={approvals.map((f) => ({ ...f, key: f.id, kind: null }))}
            onDownload={(r) => dpApprovalFile(token, dp.id, r.key).then((b) => save(b, r.file_name)).catch(fail)}
          />
        )}
      </section>

      <Modal open={editing !== null} title={editing === "name" ? "Edit name" : "Edit description"} onClose={() => setEditing(null)}>
        {editing && (
          <EditDpSetting token={token} dp={dp} setting={editing} onCancel={() => setEditing(null)}
            onSaved={(d) => { setEditing(null); onSaved(d); }} onSessionEnded={onSessionEnded} />
        )}
      </Modal>
    </>
  );
}

interface FileRow {
  key: string;
  kind: string | null; // a contract's kind; null for approval evidence
  file_name: string;
  size: number;
  uploaded_by: string | null;
  uploaded_at: string;
}

/** Files as uploaded: (Contract,) File, Size, Uploaded by, Uploaded, and a download button. */
function FileTable({ rows, onDownload }: { rows: FileRow[]; onDownload: (r: FileRow) => void }) {
  const kinds = rows.some((r) => r.kind);
  return (
    <table className="data-table">
      <colgroup>
        {kinds && <col style={{ width: "26%" }} />}
        <col />
        <col style={{ width: "80px" }} />
        <col style={{ width: "110px" }} />
        <col style={{ width: "170px" }} />
        <col style={{ width: "64px" }} />
      </colgroup>
      <thead>
        <tr>
          {kinds && <th scope="col">Contract</th>}
          <th scope="col">File</th>
          <th scope="col">Size</th>
          <th scope="col">Uploaded by</th>
          <th scope="col">Uploaded</th>
          <th scope="col">
            <span className="visually-hidden">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            {kinds && <td className="truncate">{r.kind}</td>}
            <td className="truncate">{r.file_name}</td>
            <td>{bytes(r.size)}</td>
            <td className={r.uploaded_by ? "truncate" : "muted"}>{r.uploaded_by ?? "—"}</td>
            <td>{when(r.uploaded_at)}</td>
            <td className="row-actions">
              <button type="button" className="row-btn" aria-label={`Download ${r.file_name}`} onClick={() => onDownload(r)}>
                <DownloadIcon />
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** The pop-up form for one setting (Cancel / Save); saves just that. */
function EditDpSetting({ token, dp, setting, onCancel, onSaved, onSessionEnded }: {
  token: string;
  dp: Dp;
  setting: Setting;
  onCancel: () => void;
  onSaved: (dp: Dp) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [name, setName] = useState(dp.name);
  const [description, setDescription] = useState(dp.description);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const changed = setting === "name" ? name.trim() !== dp.name : description.trim() !== dp.description;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      onSaved(await updateDp(token, dp.id, setting === "name" ? { name: name.trim() } : { description: description.trim() }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't save.");
      setSaving(false);
    }
  }

  return (
    <Form onSubmit={submit}>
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
