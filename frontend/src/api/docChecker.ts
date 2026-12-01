import { api, apiBlob } from "./http";

export type CheckStatus = "PENDING" | "RUNNING" | "DONE" | "FAILED";

/** One check of one file (an upload, or a knowledge base's synced file). */
export interface Check {
  id: string;
  file_name: string;
  file_type: string;
  size: number | null;
  status: CheckStatus;
  score: number | null;
  grade: string | null;
  units: number | null;
  unit_name: string | null; // "pages" | "slides"
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface KbCheck extends Check {
  item_id: string;
}

/** One scored dimension, as the checker reports it (score 0–100). */
export interface ReportCheck {
  key: string;
  name: string;
  weight: number;
  score: number;
  findings: string[];
  recommendations: string[];
}

/** One page or slide: its verdict and what to fix. */
export interface ReportUnit {
  n: number;
  label: string;
  kind: string;
  score: number | null;
  status: "ok" | "check" | "fix" | "blank";
  words: number;
  notes: string[];
}

export interface Report {
  file: string;
  score: number;
  grade: string;
  verdict: string;
  units: number;
  unit_name: string;
  checks: ReportCheck[];
  caps: { max_score: number; reason: string }[];
  units_detail: ReportUnit[];
  error: string | null;
}

export interface CheckDetail extends Check {
  report: Report | null;
  has_markdown: boolean;
}

export const isWaiting = (c: Pick<Check, "status">) => c.status === "PENDING" || c.status === "RUNNING";

export const listChecks = (t: string) => api<Check[]>(t, "/doc-checker/checks");
export const getCheck = (t: string, id: string) => api<CheckDetail>(t, `/doc-checker/checks/${id}`);
export const checkMarkdown = (t: string, id: string) => apiBlob(t, `/doc-checker/checks/${id}/markdown`);

export function uploadChecks(t: string, files: File[]): Promise<Check[]> {
  const body = new FormData();
  files.forEach((f) => body.append("files", f, f.name));
  return api<Check[]>(t, "/doc-checker/checks", { method: "POST", body });
}

const kbItem = (kbId: string, itemId: string) => `/knowledge-bases/${kbId}/items/${encodeURIComponent(itemId)}/check`;
export const kbChecks = (t: string, kbId: string) => api<KbCheck[]>(t, `/knowledge-bases/${kbId}/checks`);
export const kbItemCheck = (t: string, kbId: string, itemId: string) => api<CheckDetail>(t, kbItem(kbId, itemId));
export const kbItemMarkdown = (t: string, kbId: string, itemId: string) => apiBlob(t, `${kbItem(kbId, itemId)}/markdown`);

/** Files the checker accepts. */
export const ACCEPT = ".pdf,.pptx,.pptm";
export const isCheckable = (name: string) => /\.(pdf|pptx|pptm)$/i.test(name);
