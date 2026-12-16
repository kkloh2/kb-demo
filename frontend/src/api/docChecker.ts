import { api, apiBlob } from "./http";

export type CheckStatus = "PENDING" | "RUNNING" | "DONE" | "FAILED";

/** One check of one file (an upload, a knowledge base's synced file or a space document's version). */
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

/** One uploaded file's check, worked out now and not stored anywhere. */
export interface CheckResult {
  file_name: string;
  file_type: string;
  size: number;
  status: "DONE" | "FAILED";
  score: number | null;
  grade: string | null;
  units: number | null;
  unit_name: string | null;
  error: string | null;
  report: Report | null;
  markdown: string | null; // the text an AI tool would read
}

export function checkFile(t: string, file: File): Promise<CheckResult> {
  const body = new FormData();
  body.append("file", file, file.name);
  return api<CheckResult>(t, "/doc-checker/check", { method: "POST", body });
}

const kbItem = (kbId: string, itemId: string) => `/knowledge-bases/${kbId}/items/${encodeURIComponent(itemId)}/check`;
export const kbChecks = (t: string, kbId: string) => api<KbCheck[]>(t, `/knowledge-bases/${kbId}/checks`);
export const kbItemCheck = (t: string, kbId: string, itemId: string) => api<CheckDetail>(t, kbItem(kbId, itemId));
export const kbItemMarkdown = (t: string, kbId: string, itemId: string) => apiBlob(t, `${kbItem(kbId, itemId)}/markdown`);

/** A space document's check: of the version the person sees (`published`: its latest approved one). */
const spaceDoc = (spaceId: string, docId: string) => `/spaces/${spaceId}/documents/${docId}/check`;
const onlyPublished = (published: boolean) => (published ? "?published=true" : "");
export const spaceDocCheck = (t: string, spaceId: string, docId: string, published = false) =>
  api<CheckDetail>(t, `${spaceDoc(spaceId, docId)}${onlyPublished(published)}`);
export const spaceDocMarkdown = (t: string, spaceId: string, docId: string, published = false) =>
  apiBlob(t, `${spaceDoc(spaceId, docId)}/markdown${onlyPublished(published)}`);

/** Files the checker accepts. */
export const ACCEPT = ".pdf,.pptx,.pptm";
export const isCheckable = (name: string) => /\.(pdf|pptx|pptm)$/i.test(name);
