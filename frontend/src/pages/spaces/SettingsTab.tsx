import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ApiError } from "../../api/http";
import { DESCRIPTION_MAX, setSpaceMetadata, updateSpace, type MetadataPair, type SpaceDetail } from "../../api/spaces";
import { getSpaceWorkflow, setSpaceWorkflow, type NodeWorkflow } from "../../api/workflows";
import { Alert, useErrors, when } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { AlertIcon, CheckIcon, EditIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Select } from "../../components/Select";
import { TextArea } from "../../components/TextArea";
import { StepsTable } from "../approvals/StepsTable";
import { MarketplacePanels } from "../marketplace/ListingPanels";
import { checkFields, MetadataFields } from "./MetadataFields";

type Setting = "name" | "description" | "metadata";

const TITLE: Record<Setting, string> = {
  name: "Edit name",
  description: "Edit description",
  metadata: "Edit metadata",
};

type Row = { key: Setting | "workflow" | null; label: string; value: ReactNode };

/**
 * Settings (owners and platform administrators): General (name, description, the approval workflow
 * its documents go through, when created and changed) and the metadata fields its documents get,
 * each changed in its own pop-up; deleting it.
 */
export function SettingsTab({ token, space, onSaved, onDelete, onSessionEnded }: {
  token: string;
  space: SpaceDetail;
  onSaved: (s: SpaceDetail) => void;
  onDelete: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const [editing, setEditing] = useState<Setting | null>(null);
  const [workflow, setWorkflow] = useState<NodeWorkflow | null>(null);
  const [changingWorkflow, setChangingWorkflow] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const { error: workflowError, fail } = useErrors(onSessionEnded);

  useEffect(() => {
    getSpaceWorkflow(token, space.id).then(setWorkflow).catch(fail);
  }, [token, space.id, fail]);

  const general: Row[] = [
    { key: "name", label: "Name", value: space.name },
    { key: "description", label: "Description", value: space.description || <span className="muted">Not set</span> },
    {
      key: workflow ? "workflow" : null,
      label: "Workflow",
      value: workflow
        ? `${workflow.current.name} (version ${workflow.current.latest_version})`
        : <span className="muted">{workflowError ?? "Loading…"}</span>,
    },
    { key: null, label: "Created", value: `${when(space.created_at)}${space.created_by ? ` by ${space.created_by}` : ""}` },
    { key: null, label: "Last updated", value: `${when(space.updated_at)}${space.updated_by ? ` by ${space.updated_by}` : ""}` },
  ];

  return (
    <>
      <section className="panel" aria-labelledby="space-general-title">
        <div className="panel__head">
          <h2 id="space-general-title" className="panel__title">
            General
          </h2>
          <button type="button" className="btn-danger" onClick={onDelete}>
            <TrashIcon />
            Delete space
          </button>
        </div>
        <Alert tone="success" onClose={() => setNotice(null)}>{notice}</Alert>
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
                      onClick={() => {
                        setNotice(null);
                        if (r.key === "workflow") setChangingWorkflow(true);
                        else setEditing(r.key);
                      }}>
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

      <section className="panel" aria-labelledby="space-metadata-title">
        <div className="panel__head">
          <h2 id="space-metadata-title" className="panel__title">
            Metadata
          </h2>
          <button type="button" className="btn-secondary" onClick={() => setEditing("metadata")}>
            <EditIcon />
            Edit metadata
          </button>
        </div>
        {space.metadata.length === 0 ? (
          <p className="admin-message">No metadata.</p>
        ) : (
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
              {space.metadata.map((m) => (
                <tr key={m.label}>
                  <td className="truncate">{m.label}</td>
                  <td className={`truncate${m.value ? "" : " muted"}`}>{m.value || "Not set"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <Modal open={editing !== null} title={editing ? TITLE[editing] : ""} onClose={() => setEditing(null)}>
        {editing && (
          <EditSpaceSetting token={token} space={space} setting={editing} onCancel={() => setEditing(null)}
            onSaved={(s) => { setEditing(null); onSaved(s); }} onSessionEnded={onSessionEnded} />
        )}
      </Modal>

      <Modal open={changingWorkflow} title="Change workflow" onClose={() => setChangingWorkflow(false)}>
        {changingWorkflow && workflow && (
          <ChooseWorkflow data={workflow} onCancel={() => setChangingWorkflow(false)}
            onSave={async (id) => {
              const next = await setSpaceWorkflow(token, space.id, id);
              setWorkflow(next);
              setChangingWorkflow(false);
              setNotice(`New submissions go through ${next.current.name}.`);
            }} />
        )}
      </Modal>

      <MarketplacePanels token={token} kind="KNOWLEDGE" itemId={space.id} name={space.name} onSessionEnded={onSessionEnded} />
    </>
  );
}

/** The pop-up form for one setting (Cancel / Save); saves just that. */
function EditSpaceSetting({ token, space, setting, onCancel, onSaved, onSessionEnded }: {
  token: string;
  space: SpaceDetail;
  setting: Setting;
  onCancel: () => void;
  onSaved: (s: SpaceDetail) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [name, setName] = useState(space.name);
  const [description, setDescription] = useState(space.description);
  const [fields, setFields] = useState<MetadataPair[]>(space.metadata);
  const [fieldsError, setFieldsError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const changed = {
    name: name.trim() !== space.name,
    description: description.trim() !== space.description,
    metadata: JSON.stringify(checkFields(fields).pairs) !== JSON.stringify(space.metadata),
  }[setting];

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    let send: () => Promise<SpaceDetail>;
    if (setting === "metadata") {
      const checked = checkFields(fields);
      if (checked.error) {
        setFieldsError(checked.error);
        return;
      }
      send = () => setSpaceMetadata(token, space.id, checked.pairs);
    } else {
      const body = setting === "name" ? { name: name.trim() } : { description: description.trim() };
      send = () => updateSpace(token, space.id, body);
    }
    setSaving(true);
    try {
      onSaved(await send());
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
          {setting === "name" && (
            <label className="form-field">
              <span>Name</span>
              <input name="name" value={name} required maxLength={128} autoFocus onChange={(e) => setName(e.target.value)} />
              <FieldError name="name" />
            </label>
          )}
          {setting === "description" && (
            <label className="form-field">
              <span>Description</span>
              <TextArea name="description" value={description} maxLength={DESCRIPTION_MAX} autoFocus
                onChange={(e) => setDescription(e.target.value)} />
            </label>
          )}
          {setting === "metadata" && (
            <div className="form-field">
              <MetadataFields label="Metadata" value={fields} onChange={(f) => { setFields(f); setFieldsError(null); }} />
              {fieldsError && (
                <span className="field-error" role="alert">
                  <AlertIcon />
                  {fieldsError}
                </span>
              )}
            </div>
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

function ChooseWorkflow({ data, onCancel, onSave }: {
  data: NodeWorkflow;
  onCancel: () => void;
  onSave: (id: string) => Promise<void>;
}) {
  const [id, setId] = useState(data.current.id);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const picked = data.choices.find((c) => c.id === id) ?? data.current;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSave(id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't change the workflow.");
      setBusy(false);
    }
  }

  return (
    <Form onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-stack">
          <label className="form-field">
            <span>Workflow</span>
            <Select value={id} onChange={(e) => setId(e.target.value)}>
              {data.choices.map((c) => (
                <option key={c.id} value={c.id}>
                  {`${c.name}${c.is_default ? " (default)" : ""}`}
                </option>
              ))}
            </Select>
          </label>
          <StepsTable steps={picked.steps} />
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy || id === data.current.id}>
          <CheckIcon />
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </Form>
  );
}
