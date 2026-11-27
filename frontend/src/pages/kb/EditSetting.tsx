import { useCallback, useState, type FormEvent } from "react";
import { ApiError } from "../../api/http";
import { DESCRIPTION_MAX, browseKb, updateKb, type KbDetail as Kb, type ScopeEntry } from "../../api/knowledgeBases";
import { Alert } from "../../components/common";
import { CheckIcon } from "../../components/Icons";
import { FieldError, Form } from "../../components/Form";
import { TextArea } from "../../components/TextArea";
import { ScopePicker } from "./ScopePicker";
import { SyncFields, type SyncValue } from "./SyncFields";

export type Setting = "name" | "description" | "max_file_mb" | "sync" | "content" | "staging_path" | "storage_base";

export const SETTING_TITLE: Record<Setting, string> = {
  name: "Edit name",
  description: "Edit description",
  max_file_mb: "Edit file size limit",
  sync: "Edit sync schedule",
  content: "Edit content",
  staging_path: "Edit staging path",
  storage_base: "Edit storage location",
};

/** The pop-up form for one setting of a knowledge base (Cancel / Save); saves just that field. */
export function EditSetting({ token, kb, setting, onCancel, onSaved, onSessionEnded }: {
  token: string; kb: Kb; setting: Setting; onCancel: () => void; onSaved: (kb: Kb) => void; onSessionEnded: (m: string) => void;
}) {
  const [name, setName] = useState(kb.name);
  const [description, setDescription] = useState(kb.description);
  const [limit, setLimit] = useState(kb.max_file_mb);
  const [sync, setSync] = useState<SyncValue>({ schedule: kb.sync_schedule, time: kb.sync_time, days: kb.sync_days });
  const [scope, setScope] = useState<ScopeEntry[]>(kb.scope);
  const [stagingPath, setStagingPath] = useState(kb.staging_path);
  const [storageBase, setStorageBase] = useState(kb.storage_base);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const load = useCallback((itemId: string, cursor?: string) => browseKb(token, kb.id, itemId, cursor), [token, kb.id]);

  const changed = {
    name: name !== kb.name,
    description: description !== kb.description,
    max_file_mb: limit !== kb.max_file_mb,
    sync: sync.schedule !== kb.sync_schedule || sync.time !== kb.sync_time || sync.days.join() !== kb.sync_days.join(),
    content: JSON.stringify(sortScope(scope)) !== JSON.stringify(sortScope(kb.scope)),
    staging_path: stagingPath.trim() !== kb.staging_path,
    storage_base: storageBase.trim() !== kb.storage_base,
  }[setting];

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    const body = {
      name: { name },
      description: { description },
      max_file_mb: { max_file_mb: limit },
      sync: { sync_schedule: sync.schedule, sync_time: sync.time, sync_days: sync.days },
      content: { scope },
      staging_path: { staging_path: stagingPath.trim() },
      storage_base: { storage_base: storageBase.trim() },
    }[setting];
    try {
      onSaved(await updateKb(token, kb.id, body));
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
        {setting === "name" && (
          <div className="form-grid form-grid--single">
            <label className="form-field">
              <span>Name</span>
              <input name="name" value={name} onChange={(e) => setName(e.target.value)} required autoFocus />
              <FieldError name="name" />
            </label>
          </div>
        )}
        {setting === "description" && (
          <div className="form-grid form-grid--single">
            <label className="form-field">
              <span>Description</span>
              <TextArea name="description" maxLength={DESCRIPTION_MAX} value={description} autoFocus
                onChange={(e) => setDescription(e.target.value)} />
            </label>
          </div>
        )}
        {setting === "max_file_mb" && (
          <div className="form-grid form-grid--single">
            <label className="form-field">
              <span>File size limit (MB)</span>
              <input name="max_file_mb" type="number" min={1} max={10240} value={limit} required autoFocus
                onChange={(e) => setLimit(Number(e.target.value))} />
              <FieldError name="max_file_mb" />
            </label>
          </div>
        )}
        {setting === "staging_path" && (
          <div className="form-grid form-grid--single">
            <label className="form-field">
              <span>Staging path</span>
              <input name="staging_path" value={stagingPath} required autoFocus onChange={(e) => setStagingPath(e.target.value)} />
              <FieldError name="staging_path" />
            </label>
          </div>
        )}
        {setting === "storage_base" && (
          <div className="form-grid form-grid--single">
            <label className="form-field">
              <span>Storage location</span>
              <input name="storage_base" value={storageBase} required autoFocus onChange={(e) => setStorageBase(e.target.value)} />
              <FieldError name="storage_base" />
            </label>
          </div>
        )}
        {setting === "sync" && (
          <div className="form-grid">
            <SyncFields value={sync} onChange={setSync} timezone={kb.timezone} />
          </div>
        )}
        {setting === "content" && (
          <ScopePicker rootId={kb.root_item_id} load={load} value={scope} onChange={setScope}
            rootName={kb.library_name || "Library"} />
        )}
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary"
          disabled={saving || !changed || (setting === "content" && !scope.some((x) => x.mode === "INCLUDE"))}>
          <CheckIcon />
          {saving ? "Saving…" : "Save"}
        </button>
      </div>
    </Form>
  );
}

const sortScope = (s: ScopeEntry[]) => [...s].map((x) => `${x.item_id}:${x.mode}`).sort();
