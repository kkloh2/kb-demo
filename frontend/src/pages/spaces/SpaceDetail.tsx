import { useState } from "react";
import { SPACE_ROLE_LABEL, type SpaceDetail as Detail } from "../../api/spaces";
import { Alert, type Message } from "../../components/common";
import { ChevronIcon, SpacesIcon } from "../../components/Icons";
import { timeAgo } from "../../lib/time";
import { DocumentsTab } from "./DocumentsTab";
import { KnowledgeBasesTab } from "./KnowledgeBasesTab";
import { MembersTab } from "./MembersTab";
import { SettingsTab } from "./SettingsTab";

type Tab = "published" | "in_progress" | "knowledge_bases" | "users" | "settings";

/** One space: its published documents, those in progress, its connected knowledge bases, and for owners
 *  who has access and its settings (including its approval workflow). */
export function SpaceDetail({ token, space, notice, error, onClearMessage, onBack, onChanged, onSaved, onDelete,
  onOpenKb, onSessionEnded }: {
  token: string;
  space: Detail;
  notice: Message | null;
  error: string | null;
  onClearMessage: () => void;
  onBack: () => void;
  onChanged: () => void; // documents changed: refresh the counts
  onSaved: (s: Detail) => void;
  onDelete: () => void;
  onOpenKb: (kbId: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const { access } = space;
  const [tab, setTab] = useState<Tab>("published");
  const [fresh, setFresh] = useState<string[]>([]); // just uploaded: ticked on In progress, ready to submit
  const tabs: { key: Tab; label: string }[] = [
    { key: "published", label: "Published content" },
    ...(access.in_progress ? [{ key: "in_progress" as Tab, label: "In progress" }] : []),
    { key: "knowledge_bases", label: "Knowledge bases" },
    ...(access.manage
      ? [{ key: "users" as Tab, label: "Users & Groups" }, { key: "settings" as Tab, label: "Settings" }]
      : []),
  ];

  return (
    <div className="page">
      <button type="button" className="back-link" onClick={onBack}>
        <ChevronIcon dir="left" />
        All spaces
      </button>

      <header className="detail-head">
        <div className="page-head">
          <span className="detail-head__icon" aria-hidden="true">
            <SpacesIcon />
          </span>
          <h1 className="page__title">{space.name}</h1>
        </div>
        {space.description && <p className="detail-head__desc">{space.description}</p>}
        <p className="detail-head__meta">
          {access.roles.map((r) => (
            <span key={r} className="pill pill--muted">{SPACE_ROLE_LABEL[r]}</span>
          ))}
          <span>Updated {timeAgo(space.updated_at)}</span>
        </p>
      </header>

      <Alert onClose={onClearMessage}>{error}</Alert>
      <Alert tone={notice?.tone} onClose={onClearMessage}>{notice?.text}</Alert>

      <div className="tabs" role="tablist" aria-label="Space">
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" id={`space-tab-${t.key}`} aria-selected={tab === t.key}
            aria-controls={`space-panel-${t.key}`} className="tab" onClick={() => { setFresh([]); setTab(t.key); }}>
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`space-panel-${tab}`} aria-labelledby={`space-tab-${tab}`}>
        {(tab === "published" || tab === "in_progress") && (
          <DocumentsTab key={tab} token={token} space={space} view={tab} initialChosen={fresh} onChanged={onChanged}
            onUploaded={(ids) => { onChanged(); setFresh(ids); setTab("in_progress"); }} onSessionEnded={onSessionEnded} />
        )}
        {tab === "knowledge_bases" && <KnowledgeBasesTab token={token} space={space} onOpenKb={onOpenKb} onSessionEnded={onSessionEnded} />}
        {tab === "users" && access.manage && <MembersTab token={token} space={space} onChanged={onChanged} onSessionEnded={onSessionEnded} />}
        {tab === "settings" && access.manage && (
          <SettingsTab token={token} space={space} onSaved={onSaved} onDelete={onDelete} onSessionEnded={onSessionEnded} />
        )}
      </div>
    </div>
  );
}
