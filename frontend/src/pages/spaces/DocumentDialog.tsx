import { useEffect, useState } from "react";
import { ApiError } from "../../api/http";
import {
  getDocument,
  updateDocumentMetadata,
  type MetadataEntry,
  type MetadataPair,
  type SpaceDocument,
} from "../../api/spaces";
import { Alert } from "../../components/common";
import { AlertIcon, CheckIcon, RestoreIcon, TrashIcon } from "../../components/Icons";
import { checkFields, MetadataFields } from "./MetadataFields";

type FieldState = { state: "inherit" | "override" | "remove"; value: string };

/** The space's value for one of its fields, as the document sees it. */
const spaceValue = (m: MetadataEntry) => (m.state === "inherited" ? m.value ?? "" : m.space_value ?? "");

function initialFields(d: SpaceDocument): Record<string, FieldState> {
  return Object.fromEntries(
    d.metadata
      .filter((m) => m.space_field)
      .map((m) => [
        m.field_id,
        {
          state: m.state === "removed" ? "remove" : m.state === "inherited" ? "inherit" : "override",
          value: m.value ?? "",
        },
      ]),
  );
}

const initialOwn = (d: SpaceDocument): MetadataPair[] =>
  d.metadata.filter((m) => !m.space_field).map((m) => ({ label: m.label, value: m.value ?? "" }));

/**
 * The Edit metadata pop-up's body and footer (its <Modal> is the caller's): only the
 * document's metadata. Makers keep, change or remove each of the space's fields and add the document's
 * own. The file is previewed from the list's eye; submitting and deleting are on the list too.
 */
export function DocumentDialog({ token, spaceId, documentId, onCancel, onSaved, onSessionEnded }: {
  token: string;
  spaceId: string;
  documentId: string;
  onCancel: () => void;
  onSaved: (message: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [doc, setDoc] = useState<SpaceDocument | null>(null);
  const [fields, setFields] = useState<Record<string, FieldState>>({});
  const [dirty, setDirty] = useState<Set<string>>(new Set());
  const [own, setOwn] = useState<MetadataPair[]>([]);
  const [ownError, setOwnError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);

  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
    else setError(e instanceof Error ? e.message : "Something went wrong.");
  };

  useEffect(() => {
    getDocument(token, spaceId, documentId)
      .then((d) => {
        setDoc(d);
        setFields(initialFields(d));
        setOwn(initialOwn(d));
      })
      .catch(fail);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, spaceId, documentId]);

  if (!doc) {
    return (
      <div className="modal__body">
        {error ? <Alert>{error}</Alert> : <p className="admin-message">Loading…</p>}
      </div>
    );
  }

  const spaceFields = doc.metadata.filter((m) => m.space_field);
  // Blank rows aren't saved, so adding one isn't a change.
  const unsaved = dirty.size > 0 || JSON.stringify(checkFields(own).pairs) !== JSON.stringify(initialOwn(doc));

  function setField(m: MetadataEntry, next: FieldState) {
    setFields((f) => ({ ...f, [m.field_id]: next }));
    setDirty((d) => new Set(d).add(m.field_id));
  }

  async function save() {
    if (!doc) return;
    setAttempt((n) => n + 1);
    const checked = checkFields(own);
    if (checked.error) {
      setOwnError(checked.error);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const inherited = spaceFields
        .filter((m) => dirty.has(m.field_id))
        .map((m) => {
          const f = fields[m.field_id];
          return { field_id: m.field_id, state: f.state, value: f.state === "override" ? f.value.trim() : null };
        });
      await updateDocumentMetadata(token, spaceId, doc.id, { inherited, own: checked.pairs });
      onSaved(`Saved the metadata of ${doc.filename}.`);
    } catch (e) {
      fail(e);
      setBusy(false);
    }
  }

  return (
    <>
      <div className="modal__body">
        <Alert attempt={attempt} onClose={() => setError(null)}>{error}</Alert>
        <div className={spaceFields.length ? "form-stack doc-meta" : "form-stack"}>
          <label className="form-field">
            <span>Document</span>
            <input value={doc.filename} readOnly />
          </label>
          {spaceFields.length > 0 && (
            <div className="form-field">
              <span>Space metadata</span>
              {spaceFields.map((m) => {
                const f = fields[m.field_id];
                const tag = f.state === "remove" ? "Removed" : f.state === "override"
                  ? (m.state === "suggested" && !dirty.has(m.field_id) ? "Suggested" : "Changed") : null;
                return (
                  <div key={m.field_id} className="meta-edit">
                    <span className="meta-edit__label">
                      <span className="truncate">{m.label}</span>
                      {tag && <span className="pill pill--muted">{tag}</span>}
                    </span>
                    <input aria-label={m.label} value={f.state === "remove" ? "" : f.value} maxLength={512}
                      readOnly={f.state === "remove" || !m.overridable || busy}
                      placeholder={f.state === "remove" ? "Removed from this document" : undefined}
                      onChange={(e) => setField(m, {
                        state: e.target.value === spaceValue(m) ? "inherit" : "override", value: e.target.value,
                      })} />
                    <span className="meta-edit__actions">
                      <button type="button" className="row-btn" aria-label={`Use the space's value for ${m.label}`}
                        disabled={!m.overridable || f.state === "inherit" || busy}
                        onClick={() => setField(m, { state: "inherit", value: spaceValue(m) })}>
                        <RestoreIcon />
                      </button>
                      <button type="button" className="row-btn row-btn--danger" aria-label={`Remove ${m.label} from this document`}
                        disabled={!m.overridable || f.state === "remove" || busy}
                        onClick={() => setField(m, { state: "remove", value: "" })}>
                        <TrashIcon />
                      </button>
                    </span>
                  </div>
                );
              })}
            </div>
          )}
          <div className="form-field">
            <MetadataFields label={spaceFields.length ? "Additional metadata" : "Metadata"} value={own} onChange={(o) => { setOwn(o); setOwnError(null); }} />
            {ownError && (
              <span className="field-error" role="alert">
                <AlertIcon />
                {ownError}
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="btn-primary" disabled={!unsaved || busy} onClick={() => void save()}>
          <CheckIcon />
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </>
  );
}
