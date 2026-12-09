import { useCallback, useState, type FormEvent } from "react";
import { ApiError } from "../../api/http";
import {
  APPROVAL_ACCEPT,
  approvalWrong,
  browseLibrary,
  createKb,
  newKbId,
  DESCRIPTION_MAX,
  isApprovalFile,
  previewLibrary,
  resolveLibrary,
  type KbDetail,
  type Library,
  type Preview,
  type ScopeEntry,
} from "../../api/knowledgeBases";
import { Alert } from "../../components/common";
import { FileDrop } from "../../components/FileDrop";
import { FieldError, Form } from "../../components/Form";
import { TextArea } from "../../components/TextArea";
import { AlertIcon, BackIcon, CheckIcon, ForwardIcon, PlusIcon } from "../../components/Icons";
import { ScopePicker } from "./ScopePicker";
import { DEFAULT_SYNC, SyncFields, type SyncValue } from "./SyncFields";

const STEPS = ["Source", "Content", "Settings", "Approval"] as const;

/** Create a knowledge base in a pop-up, in four steps (as in Amazon Quick): the library, what to sync, how,
 *  then the approval evidence (required). */
export function KbCreate({
  token,
  mock,
  timezone,
  stagingRoot,
  storageRoot,
  onCancel,
  onCreated,
  onSessionEnded,
}: {
  token: string;
  /** A local folder stands in for SharePoint (development). */
  mock: boolean;
  /** The clock daily syncs run on, e.g. "Asia/Singapore". */
  timezone: string;
  /** Default roots: an empty path means <root>/<new knowledge base id>. */
  stagingRoot: string;
  storageRoot: string;
  onCancel: () => void;
  onCreated: (kb: KbDetail) => void;
  onSessionEnded: (message: string) => void;
}) {
  const [step, setStep] = useState(0);
  const [url, setUrl] = useState("");
  const [library, setLibrary] = useState<Library | null>(null);
  // The link as validated, and what SharePoint said is behind it. Cleared on any edit of the link, so
  // nothing validated earlier is remembered: Next needs the link validated as it is now.
  const [checked, setChecked] = useState<{ url: string; preview: Preview } | null>(null);
  const valid = checked !== null && checked.url === url;
  // Why the link didn't validate: shown under the link, like any field problem.
  const [linkError, setLinkError] = useState<{ url: string; message: string } | null>(null);
  const [scope, setScope] = useState<ScopeEntry[]>([]);
  const [form, setForm] = useState({ name: "", description: "", max_file_mb: 100, staging_path: "", storage_base: "" });
  // The new knowledge base's id: asked for on reaching Settings, shown there, and used for its paths
  // and to create it (so the id seen while creating is the one it gets).
  const [kbId, setKbId] = useState<string | null>(null);
  const [sync, setSync] = useState<SyncValue>(DEFAULT_SYNC);
  const [evidence, setEvidence] = useState<File[]>([]);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fail = (err: unknown) => {
    if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  };

  const load = useCallback(
    (itemId: string, cursor?: string) => browseLibrary(token, library!.drive_id, itemId, cursor),
    [token, library],
  );

  /** Resolve the link to its drive, then ask SharePoint for that drive's preview. */
  async function validate() {
    setLinkError(null);
    setBusy(true);
    try {
      const lib = await resolveLibrary(token, url);
      const preview = await previewLibrary(token, lib.drive_id);
      if (lib.drive_id !== library?.drive_id) setScope([]);
      setLibrary({ ...lib, library_name: preview.library_name || lib.library_name, site_name: preview.site_name || lib.site_name });
      setChecked({ url, preview });
    } catch (err) {
      setChecked(null);
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setLinkError({ url, message: err instanceof Error ? err.message : "Couldn't validate the link." });
    } finally {
      setBusy(false);
    }
  }

  async function next(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (step === 0) {
      const submitter = (e.nativeEvent as SubmitEvent).submitter;
      if (submitter?.getAttribute("name") === "validate" || !valid) await validate();
      else setStep(1);
    } else if (step === 1) {
      if (!kbId) {
        try {
          const made = await newKbId(token);
          setKbId(made.id);
          // Base path + id, unless already typed in.
          setForm((f) => ({ ...f, staging_path: f.staging_path || made.staging_path, storage_base: f.storage_base || made.storage_base }));
        } catch (err) {
          fail(err);
          return;
        }
      }
      setStep(2);
    } else if (step === 2) {
      setStep(3);
    } else if (!evidence.length) {
      setEvidenceError("Approval evidence is required: add at least one file.");
    } else {
      setBusy(true);
      try {
        onCreated(
          await createKb(token, {
            id: kbId!, // set on reaching Content, before Create can be pressed
            name: form.name,
            description: form.description,
            library_url: url,
            sync_schedule: sync.schedule,
            sync_time: sync.time,
            sync_days: sync.days,
            max_file_mb: form.max_file_mb,
            scope,
            staging_path: form.staging_path.trim() || undefined,
            storage_base: form.storage_base.trim() || undefined,
          }, evidence),
        );
      } catch (err) {
        fail(err);
        setBusy(false);
      }
    }
  }

  const included = scope.some((s) => s.mode === "INCLUDE");

  return (
    <Form onSubmit={next}>
      <div className="modal__body">
        <ol className="steps" aria-label="Steps">
          {STEPS.map((s, i) => (
            <li key={s} className="steps__item" aria-current={i === step ? "step" : undefined} data-done={i < step || undefined}>
              <span className="steps__num">{i + 1}</span>
              {s}
            </li>
          ))}
        </ol>

        {mock && step < 2 && (
          <Alert tone="info">SharePoint isn't connected yet: the mock SharePoint folder stands in for the library.</Alert>
        )}
        <Alert>{error}</Alert>

        {step === 0 && (
          <div className="form-grid form-grid--single">
            <label className="form-field">
              <span>SharePoint document library link</span>
              <span className="inline-field">
                <input name="library_url" type="url" value={url} required autoFocus
                  onChange={(e) => {
                    // Any edit, even back to a link validated before, needs validating again.
                    setUrl(e.target.value);
                    setChecked(null);
                    setLinkError(null);
                  }} />
                <button type="submit" name="validate" className="btn-secondary" disabled={busy || valid}>
                  <CheckIcon />
                  {valid ? "Validated" : busy ? "Validating…" : "Validate"}
                </button>
              </span>
              <FieldError name="library_url" />
              {linkError && linkError.url === url && (
                <span className="field-error" role="alert">
                  <AlertIcon />
                  {linkError.message}
                </span>
              )}
            </label>
          </div>
        )}

        {step === 1 && library && (
          <ScopePicker rootId={library.root_item_id} load={load} value={scope} onChange={setScope}
            rootName={library.library_name || "Library"} />
        )}

        {step === 2 && (
          <div className="form-grid">
            <label className="form-field form-field--wide">
              <span>Knowledge base ID</span>
              <input name="id" value={kbId ?? ""} readOnly />
            </label>
            <label className="form-field">
              <span>Name</span>
              <input name="name" value={form.name} onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))} required autoFocus />
              <FieldError name="name" />
            </label>
            <label className="form-field">
              <span>File size limit (MB)</span>
              <input name="max_file_mb" type="number" min={1} max={10240} value={form.max_file_mb} required
                onChange={(e) => setForm((f) => ({ ...f, max_file_mb: Number(e.target.value) }))} />
              <FieldError name="max_file_mb" />
            </label>
            <label className="form-field form-field--wide">
              <span>Description</span>
              <TextArea name="description" maxLength={DESCRIPTION_MAX} value={form.description}
                onChange={(e) => setForm((f) => ({ ...f, description: e.target.value }))} />
            </label>
            <SyncFields value={sync} onChange={setSync} timezone={timezone} />
            <label className="form-field form-field--wide">
              <span>Staging path</span>
              <input name="staging_path" value={form.staging_path} placeholder={`${stagingRoot}/(knowledge base id)`}
                onChange={(e) => setForm((f) => ({ ...f, staging_path: e.target.value }))} />
            </label>
            <label className="form-field form-field--wide">
              <span>Storage location</span>
              <input name="storage_base" value={form.storage_base} placeholder={`${storageRoot}/(knowledge base id)`}
                onChange={(e) => setForm((f) => ({ ...f, storage_base: e.target.value }))} />
            </label>
          </div>
        )}

        {step === 3 && (
          <div className="form-grid">
            <div className="form-field form-field--wide">
              <span>Approval evidence</span>
              <FileDrop files={evidence} onChange={(f) => { setEvidence(f); setEvidenceError(null); }}
                accept={APPROVAL_ACCEPT} allowed={isApprovalFile} wrongMessage={approvalWrong} error={evidenceError}
                label="Approval evidence" />
            </div>
          </div>
        )}
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        {step > 0 && (
          <button type="button" className="btn-secondary" onClick={() => { setError(null); setStep(step - 1); }}>
            <BackIcon />
            Back
          </button>
        )}
        {step < 3 ? (
          <button type="submit" className="btn-primary btn--icon-end"
            disabled={busy || (step === 0 && !valid) || (step === 1 && !included)}>
            Next
            <ForwardIcon />
          </button>
        ) : (
          <button type="submit" className="btn-primary" disabled={busy || !evidence.length}>
            <PlusIcon />
            {busy ? "Creating…" : "Create"}
          </button>
        )}
      </div>
    </Form>
  );
}
