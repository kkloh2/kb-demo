import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  addApprovals,
  APPROVAL_ACCEPT,
  approvalFile,
  approvalWrong,
  bytes,
  isApprovalFile,
  listApprovals,
  removeApproval,
  type ApprovalFile,
  type KbDetail as Kb,
} from "../../api/knowledgeBases";
import { Alert, Confirm, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { FileDrop } from "../../components/FileDrop";
import { DownloadIcon, EyeIcon, FileIcon, TrashIcon, UploadIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { SortHeader, useSort } from "../../components/Sort";
import { FileViewer, VIEWABLE } from "./FileViewer";

/**
 * Settings → Approval evidence: the files that show the knowledge base was approved (kept in Data
 * Hub, never copied to storage). Owners add and remove them; there is always at least one.
 */
export function ApprovalPanel({ token, kb, onSessionEnded }: { token: string; kb: Kb; onSessionEnded: (m: string) => void }) {
  const [files, setFiles] = useState<ApprovalFile[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<ApprovalFile | null>(null);
  const [viewing, setViewing] = useState<ApprovalFile | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  const load = useCallback(() => listApprovals(token, kb.id).then(setFiles).catch(fail), [token, kb.id, fail]);
  useEffect(() => {
    void load();
  }, [load]);

  const { sorted, sort, toggle } = useSort(
    files ?? [],
    {
      name: { value: (f) => f.file_name },
      size: { value: (f) => f.size, desc: true },
      by: { value: (f) => f.uploaded_by },
      at: { value: (f) => f.uploaded_at, desc: true },
    },
    { key: "at", dir: "desc" },
  );
  const close = useCallback(() => setViewing(null), []);
  const last = (files?.length ?? 0) <= 1;

  async function download(f: ApprovalFile) {
    try {
      const url = URL.createObjectURL(await approvalFile(token, kb.id, f.id));
      const a = document.createElement("a");
      a.href = url;
      a.download = f.file_name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      fail(e);
    }
  }

  return (
    <section className="panel" aria-labelledby="kb-approval-title">
      <div className="panel__head">
        <h2 id="kb-approval-title" className="panel__title">
          Approval evidence
        </h2>
        <button type="button" className="btn-secondary" onClick={() => setAdding(true)}>
          <UploadIcon />
          Add files
        </button>
      </div>

      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : files === null ? (
        <p className="admin-message">Loading approval evidence…</p>
      ) : files.length === 0 ? (
        <p className="admin-message">No approval evidence yet.</p>
      ) : (
        <table className="data-table">
          <colgroup>
            <col />
            <col style={{ width: "100px" }} />
            <col style={{ width: "170px" }} />
            <col style={{ width: "200px" }} />
            <col style={{ width: "120px" }} />
          </colgroup>
          <thead>
            <tr>
              <SortHeader label="File" sortKey="name" sort={sort} onSort={toggle} />
              <SortHeader label="Size" sortKey="size" sort={sort} onSort={toggle} />
              <SortHeader label="Uploaded by" sortKey="by" sort={sort} onSort={toggle} />
              <SortHeader label="Uploaded" sortKey="at" sort={sort} onSort={toggle} />
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((f) => (
              <tr key={f.id} className={viewing?.id === f.id ? "row--selected" : undefined}>
                <td>
                  <div className="item-name">
                    <span className="item-name__icon">
                      <FileIcon />
                    </span>
                    <span className="truncate">{f.file_name}</span>
                  </div>
                </td>
                <td className="muted">{bytes(f.size)}</td>
                <td>{f.uploaded_by ?? "—"}</td>
                <td>{when(f.uploaded_at)}</td>
                <td className="row-actions">
                  <button type="button" className="row-btn" aria-label={`View ${f.file_name}`}
                    disabled={!VIEWABLE.test(f.file_name)} onClick={() => setViewing(f)}>
                    <EyeIcon />
                  </button>
                  <button type="button" className="row-btn" aria-label={`Download ${f.file_name}`} onClick={() => void download(f)}>
                    <DownloadIcon />
                  </button>
                  <button type="button" className="row-btn row-btn--danger" aria-label={`Remove ${f.file_name}`}
                    disabled={last} onClick={() => setRemoving(f)}>
                    <TrashIcon />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <Modal open={adding} title="Add approval evidence" onClose={() => setAdding(false)}>
        <AddFiles
          onCancel={() => setAdding(false)}
          onAdd={async (picked) => {
            const made = await addApprovals(token, kb.id, picked);
            setAdding(false);
            setNotice(success(`Added ${made.length} ${made.length === 1 ? "file" : "files"}.`));
            await load();
          }}
        />
      </Modal>

      <Modal open={removing !== null} title="Remove approval evidence" onClose={() => setRemoving(null)}>
        {removing && (
          <Confirm
            message={`Remove ${removing.file_name} from the approval evidence? The removal is recorded in the audit log.`}
            confirmLabel="Remove"
            busyLabel="Removing…"
            icon={<TrashIcon />}
            onCancel={() => setRemoving(null)}
            onConfirm={async () => {
              await removeApproval(token, kb.id, removing.id);
              setNotice(success(`Removed ${removing.file_name}.`));
              setRemoving(null);
              if (viewing?.id === removing.id) setViewing(null);
              await load();
            }}
          />
        )}
      </Modal>

      {viewing && (
        <FileViewer key={viewing.id} name={viewing.file_name} load={() => approvalFile(token, kb.id, viewing.id)}
          onClose={close} onSessionEnded={onSessionEnded} />
      )}
    </section>
  );
}

function AddFiles({ onCancel, onAdd }: { onCancel: () => void; onAdd: (files: File[]) => Promise<void> }) {
  const [files, setFiles] = useState<File[]>([]);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!files.length) {
      setFieldError("Choose at least one file.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onAdd(files);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't add the files.");
      setBusy(false);
    }
  }

  return (
    <form noValidate onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-field">
          <span>Files</span>
          <FileDrop files={files} onChange={(f) => { setFiles(f); setFieldError(null); }} accept={APPROVAL_ACCEPT}
            allowed={isApprovalFile} wrongMessage={approvalWrong} error={fieldError} label="Approval evidence" disabled={busy} />
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy || files.length === 0}>
          <UploadIcon />
          {busy ? "Adding…" : "Add files"}
        </button>
      </div>
    </form>
  );
}
