import { useCallback, useEffect, useState } from "react";
import { DECIDE, decide, decideMany, listApprovals, type Approval, type DecisionCode } from "../../api/approvals";
import { isCheckable, spaceDocCheck, spaceDocMarkdown } from "../../api/docChecker";
import { documentFile, plural } from "../../api/spaces";
import { Alert, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { ApprovalsIcon, EyeIcon, ReportIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SelectAll } from "../../components/SelectAll";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";
import type { ModulePageProps } from "../../layouts/AppShell";
import "../../styles/spaces.css";
import { CheckSheet } from "../doc-checker/CheckSheet";
import { FileViewer, VIEWABLE } from "../kb/FileViewer";
import { ApprovalReview } from "./ApprovalReview";
import { MarketplaceReview } from "./MarketplaceReview";
import { DECISION_ICON, DecisionDialog } from "./DecisionDialog";

const COLUMNS = { title: {}, kind: {}, by: {}, at: {} };

type Deciding = { decision: DecisionCode; items: Approval[] };

/** How to fetch what a kind submitted, for the eye's preview (a kind without one can't be previewed). */
const PREVIEW: Record<string, (token: string, a: Approval) => Promise<Blob>> = {
  SPACE_DOCUMENT: (token, a) => documentFile(token, a.details.space_id, a.details.document_id),
};
const previewable = (a: Approval) => a.kind in PREVIEW && VIEWABLE.test(a.title);
/** A space document's PDF or PowerPoint file has a document check (of the submitted version). */
const reportable = (a: Approval) => a.kind === "SPACE_DOCUMENT" && isCheckable(a.title);

/**
 * Approvals: what is waiting for my decision, of every registered kind (e.g. a space's documents), in
 * the same columns whatever the kind. Decide one at a time from the side sheet, or tick several and
 * decide them together (all or none).
 */
export function ApprovalsPage({ token, onAccessChanged, onSessionEnded }: ModulePageProps) {
  const [kind, setKind] = useState("");
  const [chosen, setChosen] = useState<Set<string>>(new Set());
  const [open, setOpen] = useState<Approval | null>(null); // the Review pop-up
  const [previewing, setPreviewing] = useState<Approval | null>(null);
  const [reporting, setReporting] = useState<Approval | null>(null); // the document check's side sheet
  const [deciding, setDeciding] = useState<Deciding | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  // Paged, filtered (kind) and sorted on the server; oldest first: what has waited longest.
  const list = useServerList((p) => listApprovals(token, p, kind), COLUMNS, { key: "at", dir: "asc" }, fail, kind);
  const { rows, sort, toggle, pager } = list;
  const kinds = list.data?.kinds ?? [];
  // Ticks apply to the rows on this page; ones no longer shown are dropped.
  useEffect(() => {
    const ids = new Set(rows.map((a) => a.id));
    setChosen((c) => new Set([...c].filter((id) => ids.has(id))));
    setOpen((o) => (o && ids.has(o.id) ? o : null));
    setPreviewing((o) => (o && ids.has(o.id) ? o : null));
    setReporting((o) => (o && ids.has(o.id) ? o : null));
  }, [rows]);
  const load = list.reload;

  const shownChosen = rows.filter((a) => chosen.has(a.id));
  const toggleOne = (id: string) =>
    setChosen((c) => {
      const next = new Set(c);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const closePreview = useCallback(() => setPreviewing(null), []);

  async function run(d: Deciding, comment: string) {
    if (d.items.length === 1) await decide(token, d.items[0].id, d.decision, comment);
    else await decideMany(token, d.items.map((a) => a.id), d.decision, comment);
    setDeciding(null);
    setOpen(null);
    setChosen(new Set());
    const what = d.items.length === 1 ? d.items[0].title : plural(d.items.length, "item", "items");
    setNotice(success(`${DECIDE[d.decision].done}: ${what}.`));
    load();
    onAccessChanged(); // nothing left to decide anywhere hides Approvals
  }

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Approvals</h1>
      </div>

      <section className="panel" aria-label="Waiting for your decision">
        <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

        <div className="toolbar">
          <label className="filter">
            <span className="visually-hidden">Kind</span>
            <Select value={kind} onChange={(e) => setKind(e.target.value)}>
              <option value="">All kinds</option>
              {kinds.map((k) => (
                <option key={k.code} value={k.code}>
                  {k.label}
                </option>
              ))}
            </Select>
          </label>
          <div className="panel__actions toolbar__action">
            {(["reject", "request_changes", "approve"] as DecisionCode[]).map((d) => (
              <button key={d} type="button" className={d === "approve" ? "btn-primary" : "btn-secondary"}
                disabled={shownChosen.length === 0} onClick={() => setDeciding({ decision: d, items: shownChosen })}>
                {DECISION_ICON[d]}
                {DECIDE[d].label}
              </button>
            ))}
          </div>
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading…</p>
        ) : list.total === 0 && !kind ? (
          <p className="admin-message">Nothing is waiting for your decision.</p>
        ) : list.total === 0 ? (
          <p className="admin-message">Nothing matches.</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col style={{ width: "44px" }} />
                <col />
                <col style={{ width: "180px" }} />
                <col style={{ width: "200px" }} />
                <col style={{ width: "170px" }} />
                <col style={{ width: "128px" }} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">
                    <SelectAll total={rows.length} chosen={shownChosen.length}
                      onChange={(on) => setChosen(on ? new Set(rows.map((a) => a.id)) : new Set())} />
                  </th>
                  <SortHeader label="Title" sortKey="title" sort={sort} onSort={toggle} />
                  <SortHeader label="Kind" sortKey="kind" sort={sort} onSort={toggle} />
                  <SortHeader label="Submitted by" sortKey="by" sort={sort} onSort={toggle} />
                  <SortHeader label="Submitted on" sortKey="at" sort={sort} onSort={toggle} />
                  <th scope="col">
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((a) => (
                  <tr key={a.id} className={previewing?.id === a.id || reporting?.id === a.id || chosen.has(a.id) ? "row--selected" : undefined}>
                    <td>
                      <input type="checkbox" className="row-check" aria-label={`Select ${a.title}`} checked={chosen.has(a.id)}
                        onChange={() => toggleOne(a.id)} />
                    </td>
                    <td>
                      <div className="item-name">
                        <span className="truncate">{a.title}</span>
                        {a.round > 1 && <span className="pill pill--warn version-round">{`Round ${a.round}`}</span>}
                      </div>
                    </td>
                    <td className="truncate">{a.kind_label}</td>
                    <td className="truncate">{a.submitted_by?.name ?? "—"}</td>
                    <td>{when(a.submitted_at)}</td>
                    <td className="row-actions">
                      <button type="button" className="row-btn" aria-label={`View ${a.title}`}
                        disabled={!previewable(a)} onClick={() => { setReporting(null); setPreviewing(a); }}>
                        <EyeIcon />
                      </button>
                      <button type="button" className="row-btn" aria-label={`Open the document check for ${a.title}`}
                        disabled={!reportable(a)} onClick={() => { setPreviewing(null); setReporting(a); }}>
                        <ReportIcon />
                      </button>
                      <button type="button" className="row-btn" aria-label={`Review ${a.title}`} onClick={() => setOpen(a)}>
                        <ApprovalsIcon />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </section>

      {previewing && (
        <FileViewer key={previewing.id} name={previewing.title} load={() => PREVIEW[previewing.kind](token, previewing)}
          onClose={closePreview} onSessionEnded={onSessionEnded} />
      )}
      {reporting && (
        <CheckSheet key={`report:${reporting.id}`} title={reporting.title.split("/").pop() ?? reporting.title}
          version={reporting.id}
          load={() => spaceDocCheck(token, reporting.details.space_id, reporting.details.document_id)}
          loadMarkdown={() => spaceDocMarkdown(token, reporting.details.space_id, reporting.details.document_id)}
          onClose={() => setReporting(null)} onSessionEnded={onSessionEnded} />
      )}

      <Modal open={open !== null} size="large" title="Review" onClose={() => setOpen(null)}>
        {open && (open.kind.startsWith("MARKETPLACE_") ? (
          <MarketplaceReview key={open.id} approval={open} onCancel={() => setOpen(null)}
            onDecide={(decision) => setDeciding({ decision, items: [open] })} />
        ) : (
          <ApprovalReview key={open.id} token={token} approval={open} onCancel={() => setOpen(null)}
            onSessionEnded={onSessionEnded} onDecide={(decision) => setDeciding({ decision, items: [open] })} />
        ))}
      </Modal>

      <Modal open={deciding !== null}
        title={deciding ? `${DECIDE[deciding.decision].title} ${deciding.items.length === 1 ? deciding.items[0].title : plural(deciding.items.length, "item", "items")}` : ""}
        onClose={() => setDeciding(null)}>
        {deciding && (
          <DecisionDialog decision={deciding.decision} count={deciding.items.length} onCancel={() => setDeciding(null)}
            onSessionEnded={onSessionEnded} onDecide={(comment) => run(deciding, comment)} />
        )}
      </Modal>
    </div>
  );
}
