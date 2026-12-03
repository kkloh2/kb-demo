import { STATUS_LABEL, type DocumentStatus } from "../../api/spaces";

type Tone = "ok" | "info" | "warn" | "bad" | "muted";

const TONE: Record<DocumentStatus, Tone> = {
  draft: "muted",
  pending_approval: "info",
  changes_requested: "warn",
  approved: "ok",
  rejected: "bad",
};

export const DOC_STATUSES = Object.keys(TONE) as DocumentStatus[];

export function DocStatusPill({ status }: { status: DocumentStatus }) {
  return <span className={`pill pill--${TONE[status]}`}>{STATUS_LABEL[status]}</span>;
}
