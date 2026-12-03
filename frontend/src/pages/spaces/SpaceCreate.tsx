import { useState, type FormEvent } from "react";
import { ApiError } from "../../api/http";
import { createSpace, DESCRIPTION_MAX, type MetadataPair, type SpaceDetail } from "../../api/spaces";
import { Alert } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { AlertIcon, PlusIcon } from "../../components/Icons";
import { TextArea } from "../../components/TextArea";
import { checkFields, MetadataFields } from "./MetadataFields";

/** Create a space: its name, description and the metadata fields its documents get. */
export function SpaceCreate({ token, onCancel, onCreated, onSessionEnded }: {
  token: string;
  onCancel: () => void;
  onCreated: (s: SpaceDetail) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [fields, setFields] = useState<MetadataPair[]>([]);
  const [fieldsError, setFieldsError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    const checked = checkFields(fields);
    if (checked.error) {
      setFieldsError(checked.error);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      onCreated(await createSpace(token, { name: name.trim(), description: description.trim(), metadata: checked.pairs }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't create the space.");
      setBusy(false);
    }
  }

  return (
    <Form onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-grid form-grid--single">
          <label className="form-field">
            <span>Name</span>
            <input name="name" value={name} required maxLength={128} autoFocus onChange={(e) => setName(e.target.value)} />
            <FieldError name="name" />
          </label>
          <label className="form-field">
            <span>Description</span>
            <TextArea name="description" value={description} maxLength={DESCRIPTION_MAX}
              onChange={(e) => setDescription(e.target.value)} />
          </label>
          <div className="form-field">
            <MetadataFields label="Metadata" value={fields} onChange={(f) => { setFields(f); setFieldsError(null); }} />
            {fieldsError && (
              <span className="field-error" role="alert">
                <AlertIcon />
                {fieldsError}
              </span>
            )}
          </div>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          <PlusIcon />
          {busy ? "Creating…" : "Create"}
        </button>
      </div>
    </Form>
  );
}
