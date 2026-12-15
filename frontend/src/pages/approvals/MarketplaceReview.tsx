import type { ReactNode } from "react";
import type { Approval, DecisionCode } from "../../api/approvals";
import { DECIDE } from "../../api/approvals";
import { when } from "../../components/common";
import { DECISION_ICON } from "./DecisionDialog";

/** What the Marketplace stores on its requests (app/marketplace). */
interface MarketplaceDetails {
  catalog: string;
  item_name: string;
  description?: string;
  version: string;
  notes?: string; // publishing: what changed
  subscriber?: string; // subscribing
  reason?: string;
}

/** The Review pop-up's body and footer for the Marketplace's requests: a version to publish (the Admin group decides),
 *  or a subscription (the item's owners decide). */
export function MarketplaceReview({ approval, onCancel, onDecide }: {
  approval: Approval;
  onCancel: () => void;
  onDecide: (d: DecisionCode) => void;
}) {
  const d = approval.details as unknown as MarketplaceDetails;
  const publishing = approval.kind === "MARKETPLACE_PUBLISH";
  const rows: [string, ReactNode][] = publishing
    ? [
        ["Kind", approval.kind_label],
        ["Catalog", d.catalog],
        ["Name", d.item_name],
        ["Description", d.description || <span className="muted">Not set</span>],
        ["Version", d.version],
        ["What changed", d.notes || <span className="muted">—</span>],
        ["Round", approval.round],
        ["Submitted by", approval.submitted_by?.name ?? "—"],
        ["Submitted on", when(approval.submitted_at)],
      ]
    : [
        ["Kind", approval.kind_label],
        ["Catalog", d.catalog],
        ["Name", d.item_name],
        ["Version", d.version || "—"],
        ["Subscriber", d.subscriber ?? approval.submitted_by?.name ?? "—"],
        ["Reason", d.reason ?? "—"],
        ["Round", approval.round],
        ["Requested on", when(approval.submitted_at)],
      ];

  return (
    <>
      <div className="modal__body">
        <section className="doc-sheet__section" aria-labelledby="approval-about-title">
          <div className="doc-sheet__head">
            <h3 id="approval-about-title" className="doc-sheet__title">
              {publishing ? "Version" : "Subscription"}
            </h3>
          </div>
          <table className="data-table data-table--fields">
            <colgroup>
              <col style={{ width: "34%" }} />
              <col />
            </colgroup>
            <tbody>
              {rows.map(([label, value]) => (
                <tr key={label}>
                  <td>{label}</td>
                  <td>{value}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        {(["reject", "request_changes", "approve"] as DecisionCode[]).map((c) => (
          <button key={c} type="button" className={c === "approve" ? "btn-primary" : "btn-secondary"} onClick={() => onDecide(c)}>
            {DECISION_ICON[c]}
            {DECIDE[c].label}
          </button>
        ))}
      </div>
    </>
  );
}
