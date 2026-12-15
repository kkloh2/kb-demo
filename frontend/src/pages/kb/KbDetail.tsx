import { useEffect, useState, type ReactNode } from "react";
import { latestRuns, type KbDetail as Kb, type Run, type ScopeEntry } from "../../api/knowledgeBases";
import { Alert, useErrors, when, type Message } from "../../components/common";
import { BookIcon, ChevronIcon, EditIcon, SyncIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { timeAgo } from "../../lib/time";
import { ApprovalPanel } from "./ApprovalPanel";
import { EditSetting, SETTING_TITLE, type Setting } from "./EditSetting";
import { KbStatusPill } from "./pills";
import { isWholeLibrary } from "./ScopePicker";
import { SyncedContentTab } from "./SyncedContent";
import { describeSync, zoneName } from "./SyncFields";
import { ReportsTab, SchedulesTab } from "./SyncTabs";
import { UsersTab } from "./UsersTab";

type Tab = "synced" | "schedules" | "reports" | "users" | "settings";

interface Props {
  token: string;
  kb: Kb;
  /** A platform administrator: may change where the files are kept. */
  isAdmin: boolean;
  notice: Message | null;
  error: string | null;
  onClearMessage: () => void;
  onBack: () => void;
  onSync: () => void;
  onDelete: () => void;
  onSaved: (kb: Kb) => void;
  onSessionEnded: (message: string) => void;
}

/** One knowledge base: its items, its sync history, and (for owners) its settings. */
export function KbDetail({ token, kb, isAdmin, notice, error, onClearMessage, onBack, onSync, onDelete, onSaved, onSessionEnded }: Props) {
  const manage = kb.permissions.includes("knowledge_bases.manage");
  const [tab, setTab] = useState<Tab>("synced");
  const tabs: { key: Tab; label: string }[] = [
    { key: "synced", label: "Synced content" },
    { key: "schedules", label: "Sync schedules" },
    { key: "reports", label: "Sync reports" },
    ...(manage || isAdmin ? [{ key: "users" as Tab, label: "Users & Groups" }] : []),
    ...(manage ? [{ key: "settings" as Tab, label: "Settings" }] : []),
  ];
  const syncing = kb.running || kb.sync_status === "SYNCING";

  // The syncs so far, shared by Sync schedules and Sync reports; read again as syncs start and end.
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const { error: runsError, fail } = useErrors(onSessionEnded);
  useEffect(() => {
    latestRuns(token, kb.id).then(setRuns).catch(fail); // the latest 100, for picking a report
  }, [token, kb.id, kb.last_sync_at, kb.running, fail]);

  return (
    <div className="page">
      <button type="button" className="back-link" onClick={onBack}>
        <ChevronIcon dir="left" />
        All knowledge bases
      </button>

      <header className="detail-head">
        <div className="page-head">
          <span className="detail-head__icon" aria-hidden="true">
            <BookIcon />
          </span>
          <h1 className="page__title">{kb.name}</h1>
          <div className="page-head__actions">
            {manage && (
              <>
                <button type="button" className="btn-secondary" disabled={syncing} onClick={onSync}>
                  <SyncIcon />
                  {syncing ? "Syncing…" : "Sync now"}
                </button>
              </>
            )}
          </div>
        </div>
        {kb.description && <p className="detail-head__desc">{kb.description}</p>}
        <p className="detail-head__meta">
          <KbStatusPill status={syncing ? "SYNCING" : kb.sync_status} />
          <span>{kb.last_sync_at ? `Last synced ${timeAgo(kb.last_sync_at)}` : "Never synced"}</span>
          <span aria-hidden="true">·</span>
          <span>
            {describeSync(kb.sync_schedule, kb.sync_time, kb.sync_days)}
            {kb.sync_schedule === "DAILY" ? ` (${zoneName(kb.timezone)})` : ""}
          </span>
        </p>
      </header>

      <Alert onClose={onClearMessage}>{error}</Alert>
      <Alert tone={notice?.tone} onClose={onClearMessage}>{notice?.text}</Alert>

      <div className="tabs" role="tablist" aria-label="Knowledge base">
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" id={`kb-tab-${t.key}`} aria-selected={tab === t.key}
            aria-controls={`kb-panel-${t.key}`} className="tab" onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`kb-panel-${tab}`} aria-labelledby={`kb-tab-${tab}`}>
        {tab === "synced" && <SyncedContentTab token={token} kb={kb} onSessionEnded={onSessionEnded} />}
        {tab === "schedules" && (
          <SchedulesTab token={token} kb={kb} manage={manage} syncing={syncing} runs={runs} error={runsError}
            onReport={(id) => { setRunId(id); setTab("reports"); }} onSaved={onSaved} onSessionEnded={onSessionEnded} />
        )}
        {tab === "reports" && (
          <ReportsTab token={token} kb={kb} runs={runs} error={runsError} runId={runId} onPick={setRunId}
            onSessionEnded={onSessionEnded} />
        )}
        {tab === "users" && (manage || isAdmin) && <UsersTab token={token} kb={kb} onSessionEnded={onSessionEnded} />}
        {tab === "settings" && manage && (
          <SettingsTab token={token} kb={kb} isAdmin={isAdmin} syncing={syncing} onSaved={onSaved} onDelete={onDelete}
            onSessionEnded={onSessionEnded} />
        )}
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- settings

type Row = { key: Setting | null; label: string; value: ReactNode; title?: string };

/** "1 file, 1 folder"; "3 files, 2 folders, 1 left out" — a count, so a long selection stays one line. */
function countScope(scope: ScopeEntry[]): string {
  const n = (k: number, one: string) => `${k} ${one}${k === 1 ? "" : "s"}`;
  if (isWholeLibrary(scope)) {
    const out = scope.filter((x) => x.mode === "EXCLUDE").length;
    return "Whole library" + (out ? `, ${out} left out` : "");
  }
  const inc = scope.filter((x) => x.mode === "INCLUDE");
  const folders = inc.filter((x) => x.kind === "FOLDER").length;
  const files = inc.length - folders;
  const out = scope.length - inc.length;
  const parts = [files ? n(files, "file") : "", folders ? n(folders, "folder") : "", out ? `${out} left out` : ""].filter(Boolean);
  return parts.join(", ") || "Nothing selected";
}

/** Settings in groups (General; Library with what's synced from it), as Setting | Value rows that owners
 *  change one at a time in its own pop-up; then the approval evidence. */
function SettingsTab({ token, kb, isAdmin, syncing, onSaved, onDelete, onSessionEnded }: {
  token: string; kb: Kb; isAdmin: boolean; syncing: boolean; onSaved: (kb: Kb) => void; onDelete: () => void; onSessionEnded: (m: string) => void;
}) {
  const [editing, setEditing] = useState<Setting | null>(null);
  const general: Row[] = [
    { key: null, label: "Knowledge base ID", value: kb.id },
    { key: "name", label: "Name", value: kb.name, title: kb.name },
    { key: "description", label: "Description", value: kb.description || <span className="muted">Not set</span>, title: kb.description },
    { key: null, label: "Created", value: `${when(kb.created_at)}${kb.created_by ? ` by ${kb.created_by}` : ""}` },
    { key: null, label: "Last updated", value: `${when(kb.updated_at)}${kb.updated_by ? ` by ${kb.updated_by}` : ""}` },
  ];
  const library: Row[] = [
    {
      key: null,
      label: "Library",
      value: (
        <a href={kb.library_url} target="_blank" rel="noreferrer">
          {[kb.site_name, kb.library_name].filter(Boolean).join(" · ") || kb.library_url}
        </a>
      ),
    },
    { key: "content", label: "Content", value: countScope(kb.scope) },
    { key: "max_file_mb", label: "File size limit", value: `${kb.max_file_mb} MB` },
    { key: "staging_path", label: "Staging path", value: kb.staging_path, title: kb.staging_path },
    { key: "storage_base", label: "Storage location", value: kb.storage_base, title: kb.storage_base },
  ];
  // Where files are kept is for platform administrators only (shown disabled to others).
  const locked = (r: Row) => syncing || ((r.key === "staging_path" || r.key === "storage_base") && !isAdmin);
  const edit = (r: Row) =>
    r.key ? (
      <button type="button" className="row-btn" aria-label={`Edit ${r.label.toLowerCase()}`} disabled={locked(r)} onClick={() => setEditing(r.key)}>
        <EditIcon />
      </button>
    ) : (
      <span className="row-btn row-btn--spacer" aria-hidden="true" />
    );

  return (
    <>
      <section className="panel" aria-labelledby="kb-general-title">
        <div className="panel__head">
          <h2 id="kb-general-title" className="panel__title">
            General
          </h2>
          <button type="button" className="btn-danger" disabled={syncing} onClick={onDelete}>
            <TrashIcon />
            Delete knowledge base
          </button>
        </div>
        <SettingTable rows={general} edit={edit} />
      </section>
      <section className="panel" aria-labelledby="kb-library-title">
        <div className="panel__head">
          <h2 id="kb-library-title" className="panel__title">
            Library
          </h2>
        </div>
        <SettingTable rows={library} edit={edit} />
      </section>
      <ApprovalPanel token={token} kb={kb} onSessionEnded={onSessionEnded} />

      <Modal open={editing !== null} title={editing ? SETTING_TITLE[editing] : ""} size={editing === "content" ? "large" : "default"}
        onClose={() => setEditing(null)}>
        {editing && (
          <EditSetting token={token} kb={kb} setting={editing} onCancel={() => setEditing(null)}
            onSaved={(k) => { setEditing(null); onSaved(k); }} onSessionEnded={onSessionEnded} />
        )}
      </Modal>
    </>
  );
}

function SettingTable({ rows, edit }: { rows: Row[]; edit: (r: Row) => ReactNode }) {
  return (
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
            <td className="row-actions">{edit(r)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
