import { useState, type FormEvent } from "react";
import { createBusinessDomain, type BusinessDomain } from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { Alert } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { PlusIcon } from "../../components/Icons";
import { TextArea } from "../../components/TextArea";

/** Create a business domain: its name and description. Data products are then connected to it. */
export function BusinessDomainCreate({ token, onCancel, onCreated, onSessionEnded }: {
  token: string;
  onCancel: () => void;
  onCreated: (d: BusinessDomain) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onCreated(await createBusinessDomain(token, { name: name.trim(), description: description.trim() }));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't create the business domain.");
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
            <input name="name" value={name} required maxLength={256} autoFocus onChange={(e) => setName(e.target.value)} />
            <FieldError name="name" />
          </label>
          <label className="form-field">
            <span>Description</span>
            <TextArea name="description" value={description} onChange={(e) => setDescription(e.target.value)} />
          </label>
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
