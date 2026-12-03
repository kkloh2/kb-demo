/** Approvals: what is waiting for my decision (see backend app/approvals). */

import { listQuery, type ListParams, type Page } from "./paging";
import { api } from "./http";

export interface PersonRef {
  lan_id: string;
  name: string;
}

/** The facts Spaces stores on a document's request (details). */
export interface DocumentDetails {
  space_id: string;
  space_name: string;
  document_id: string;
  folder: string;
  filename: string;
  version: number;
  size_bytes: number;
  content_type: string | null;
  uploaded_by: string | null;
}

export interface Approval {
  id: string; // the task
  request_id: string;
  kind: string; // e.g. SPACE_DOCUMENT
  kind_label: string; // e.g. Document
  title: string;
  step: string;
  round: number;
  subject_id: string;
  subject_version: number | null;
  maker: PersonRef | null;
  submitted_by: PersonRef | null;
  submitted_at: string;
  details: DocumentDetails;
}

export type DecisionCode = "approve" | "reject" | "request_changes";
export type Decision = "APPROVED" | "REJECTED" | "CHANGES_REQUESTED";

export const DECISION_LABEL: Record<Decision, string> = {
  APPROVED: "Approved",
  REJECTED: "Rejected",
  CHANGES_REQUESTED: "Changes requested",
};

/** The buttons: what each does, and whether it needs a comment. */
export const DECIDE: Record<DecisionCode, { label: string; title: string; done: string; comment: boolean }> = {
  approve: { label: "Approve", title: "Approve", done: "Approved", comment: false },
  request_changes: { label: "Request changes", title: "Request changes", done: "Sent back for changes", comment: true },
  reject: { label: "Reject", title: "Reject", done: "Rejected", comment: true },
};

const json = (body: unknown) => JSON.stringify(body);

export interface ApprovalPage extends Page<Approval> {
  kinds: { code: string; label: string }[]; // every registered approval kind, for the filter
}
export const listApprovals = (t: string, p: ListParams, kind = "") => api<ApprovalPage>(t, `/approvals?${listQuery(p, { kind })}`);
export const getApproval = (t: string, id: string) => api<Approval>(t, `/approvals/${id}`);
export const decide = (t: string, id: string, decision: DecisionCode, comment: string) =>
  api<void>(t, `/approvals/${id}/decision`, { method: "POST", body: json({ decision, comment }) });
export const decideMany = (t: string, ids: string[], decision: DecisionCode, comment: string) =>
  api<{ decided: number }>(t, "/approvals/decisions", { method: "POST", body: json({ task_ids: ids, decision, comment }) });

// --------------------------------------------------------------------------- history (shown by features)

export interface RoundHistory {
  round: number;
  step: string; // the review step's name
  status: "OPEN" | "CLOSED";
  outcome: Decision | "CANCELLED" | null;
  submitted_by: PersonRef | null;
  submitted_at: string;
  decision: { decision: Decision; comment: string | null; decided_by: PersonRef | null; decided_at: string } | null;
}

export interface RequestHistory {
  id: string;
  status: "PENDING" | "CHANGES_REQUESTED" | "APPROVED" | "REJECTED" | "CANCELLED";
  subject_version: number | null;
  submitted_at: string;
  completed_at: string | null;
  rounds: RoundHistory[]; // newest first
}
