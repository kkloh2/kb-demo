import { useEffect, useState } from "react";
import type { Approval, DecisionCode, RequestHistory } from "../../api/approvals";
import { DECIDE } from "../../api/approvals";
import { isCheckable, isWaiting, spaceDocCheck, type CheckDetail } from "../../api/docChecker";
import { ApiError } from "../../api/http";
import { bytes } from "../../api/knowledgeBases";
import { documentHistory, getDocument, type SpaceDocument } from "../../api/spaces";
import { Alert, when } from "../../components/common";
import { CheckReport } from "../doc-checker/CheckSheet";
import { DECISION_ICON } from "./DecisionDialog";
import { HistoryTable } from "./HistoryTable";

/**
 * The Review pop-up's body and footer (its <Modal> is the caller's): one page with the submission's
 * details, its metadata, the document checker's report of the submitted file, its approval history, and the three decisions (each asks for its comment on top). The
 * file itself is previewed from the list's eye.
 */
export function ApprovalReview({ token, approval, onCancel, onDecide, onSessionEnded }: {
  token: string;
  approval: Approval;
  onCancel: () => void;
  onDecide: (d: DecisionCode) => void;
  onSessionEnded: (m: string) => void;
}) {
  const { space_id: spaceId, document_id: docId } = approval.details;
  const [doc, setDoc] = useState<SpaceDocument | null>(null);
  const [history, setHistory] = useState<RequestHistory[] | null>(null);
  const [check, setCheck] = useState<CheckDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
    else setError(e instanceof Error ? e.message : "Something went wrong.");
  };

  useEffect(() => {
    getDocument(token, spaceId, docId).then(setDoc).catch(fail);
    documentHistory(token, spaceId, docId).then(setHistory).catch(fail);
    // The sheet is keyed per approval.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The document check of the submitted version, once the checker has a result (it may still be running).
  const checkState = doc?.check ? `${doc.check.status}:${doc.check.finished_at}` : null;
  useEffect(() => {
    if (!doc?.check || isWaiting(doc.check)) return;
    let live = true;
    spaceDocCheck(token, spaceId, docId).then((c) => live && setCheck(c)).catch((e) => live && fail(e));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [checkState]);
  // Still checking: look again until it's done.
  useEffect(() => {
    if (!doc?.check || !isWaiting(doc.check)) return;
    const id = window.setTimeout(() => getDocument(token, spaceId, docId).then(setDoc).catch(fail), 5000);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [doc]);

  return (
    <>
      <div className="modal__body">
        <Alert onClose={() => setError(null)}>{error}</Alert>

        <div>
              <section className="doc-sheet__section" aria-labelledby="approval-about-title">
                <div className="doc-sheet__head">
                  <h3 id="approval-about-title" className="doc-sheet__title">
                    Submission
                  </h3>
                </div>
                <table className="data-table">
                  <colgroup>
                    <col style={{ width: "34%" }} />
                    <col />
                  </colgroup>
                  <tbody>
                    <tr>
                      <td>Document</td>
                      <td className="truncate">{approval.title}</td>
                    </tr>
                    <tr>
                      <td>Kind</td>
                      <td>{approval.kind_label}</td>
                    </tr>
                    <tr>
                      <td>Space</td>
                      <td className="truncate">{approval.details.space_name}</td>
                    </tr>
                    <tr>
                      <td>Path</td>
                      <td className="truncate">{`/${approval.details.folder ?? ""}`}</td>
                    </tr>
                    <tr>
                      <td>Version</td>
                      <td>{approval.details.version}</td>
                    </tr>
                    <tr>
                      <td>Round</td>
                      <td>{approval.round}</td>
                    </tr>
                    <tr>
                      <td>Size</td>
                      <td>{bytes(approval.details.size_bytes)}</td>
                    </tr>
                    <tr>
                      <td>Uploaded by</td>
                      <td className="truncate">{approval.maker?.name ?? approval.details.uploaded_by ?? "—"}</td>
                    </tr>
                    <tr>
                      <td>Submitted by</td>
                      <td className="truncate">{approval.submitted_by?.name ?? "—"}</td>
                    </tr>
                    <tr>
                      <td>Submitted on</td>
                      <td>{when(approval.submitted_at)}</td>
                    </tr>
                  </tbody>
                </table>
              </section>

              <section className="doc-sheet__section" aria-labelledby="approval-meta-title">
                <div className="doc-sheet__head">
                  <h3 id="approval-meta-title" className="doc-sheet__title">
                    Metadata
                  </h3>
                </div>
                {doc === null ? (
                  <p className="admin-message">Loading…</p>
                ) : doc.metadata.length === 0 ? (
                  <p className="admin-message">No metadata.</p>
                ) : (
                  <table className="data-table">
                    <colgroup>
                      <col style={{ width: "34%" }} />
                      <col />
                      <col style={{ width: "110px" }} />
                    </colgroup>
                    <thead>
                      <tr>
                        <th scope="col">Field</th>
                        <th scope="col">Value</th>
                        <th scope="col">Source</th>
                      </tr>
                    </thead>
                    <tbody>
                      {doc.metadata.map((m) => (
                        <tr key={m.field_id}>
                          <td className="truncate">{m.label}</td>
                          <td className={`truncate${m.value ? "" : " muted"}`}>
                            {m.value === null ? "Removed" : m.value || "Not set"}
                          </td>
                          <td className="muted">
                            {!m.space_field ? "Document" : m.state === "overridden" ? "Changed" : m.state === "removed" ? "Removed" : "Space"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </section>

          <section className="doc-sheet__section" aria-labelledby="approval-check-title">
            <div className="doc-sheet__head">
              <h3 id="approval-check-title" className="doc-sheet__title">
                Document check
              </h3>
            </div>
            {doc === null ? (
              <p className="admin-message">Loading…</p>
            ) : !doc.check ? (
              <p className="admin-message">
                {isCheckable(doc.filename) ? "This file hasn't been checked yet." : "Only PDF and PowerPoint files are checked."}
              </p>
            ) : isWaiting(doc.check) ? (
              <p className="admin-message">Checking this file…</p>
            ) : check === null ? (
              <p className="admin-message">Loading…</p>
            ) : check.status === "FAILED" || !check.report ? (
              <Alert tone="warn">{check.error ?? "This file couldn't be checked."}</Alert>
            ) : (
              <CheckReport check={check} />
            )}
          </section>

          <section className="doc-sheet__section" aria-labelledby="approval-history-title">
            <div className="doc-sheet__head">
              <h3 id="approval-history-title" className="doc-sheet__title">
                History
              </h3>
            </div>
            {history === null ? <p className="admin-message">Loading…</p> : <HistoryTable items={history} />}
          </section>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        {(["reject", "request_changes", "approve"] as DecisionCode[]).map((d) => (
          <button key={d} type="button" className={d === "approve" ? "btn-primary" : "btn-secondary"} onClick={() => onDecide(d)}>
            {DECISION_ICON[d]}
            {DECIDE[d].label}
          </button>
        ))}
      </div>
    </>
  );
}
