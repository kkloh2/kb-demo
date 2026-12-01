/** Knowledge bases: SharePoint document libraries synced into Data Hub (see backend app/knowledge_bases). */

import { api, apiBlob } from "./http";

/** The most characters a knowledge base's description may have (the server checks it too). */
export const DESCRIPTION_MAX = 500;

export type Schedule = "MANUAL" | "DAILY";
export type KbStatus = "NEW" | "SYNCING" | "READY" | "PARTIAL" | "FAILED";
export type ItemStatus = "ADDED" | "MODIFIED" | "UNMODIFIED" | "DELETED" | "FAILED" | "SKIPPED" | "BLOCKED";
export type Kind = "FOLDER" | "FILE";

export interface Library {
  drive_id: string;
  root_item_id: string;
  library_name: string;
  site_name: string;
  web_url: string;
}

/** A library's top level, shown when its link is validated. */
export interface Preview extends Library {
  folders: number;
  files: number;
}

export interface Entry {
  item_id: string;
  name: string;
  kind: Kind;
  size: number | null;
  modified_at: string | null;
  child_count: number | null;
}

export interface ScopeEntry {
  item_id: string;
  kind: Kind;
  mode: "INCLUDE" | "EXCLUDE";
  path: string; // in the library, e.g. "/Policies/Credit"
}

export interface Kb {
  id: string; // UUIDv7
  node_id: number; // its access node (for /api/nodes/{node_id}/grants)
  staging_path: string; // local folder the sync writes to
  storage_base: string; // final place (folder, s3://, hdfs://); a file is at storage_base + its path
  name: string;
  description: string;
  library_url: string;
  library_name: string;
  site_name: string;
  sync_schedule: Schedule;
  sync_time: string; // "HH:MM", for DAILY
  sync_days: number[]; // 0 = Monday … 6 = Sunday
  timezone: string; // the clock sync_time and sync_days are read on
  max_file_mb: number;
  sync_status: KbStatus;
  running: boolean;
  last_sync_at: string | null;
  last_changed_at: string | null; // when a sync last added, changed or removed a file
  next_sync_at: string | null;
  created_by: string | null;
  created_at: string;
  updated_by: string | null;
  updated_at: string; // when the settings last changed (not syncs)
  files: Partial<Record<ItemStatus, number>>;
  permissions: string[];
}

export interface KbDetail extends Kb {
  drive_id: string;
  root_item_id: string;
  scope: ScopeEntry[];
}

export interface Item {
  item_id: string;
  kind: Kind;
  name: string;
  path: string;
  size: number | null;
  modified_at: string | null;
  status: ItemStatus;
  error: string | null;
  synced_at: string | null;
  location: string; // where it is in storage: storage_base + path
  has_local_copy: boolean; // a copy is in Data Hub: it can be viewed
}

export interface Run {
  id: string; // UUIDv7
  trigger: "CREATE" | "MANUAL" | "SCHEDULE" | "SETTINGS";
  started_by: string | null;
  started_at: string;
  finished_at: string | null;
  status: "RUNNING" | "SUCCEEDED" | "PARTIAL" | "FAILED";
  error: string | null;
  added: number;
  modified: number;
  unmodified: number;
  deleted: number;
  failed: number;
  skipped: number;
  blocked: number;
}

export interface RunDetail extends Run {
  items: { item_id: string; path: string; location: string; size: number | null; status: ItemStatus; error: string | null }[]; // files only
}

export interface KbIn {
  name: string;
  description: string;
  library_url: string;
  sync_schedule: Schedule;
  sync_time: string;
  sync_days: number[];
  max_file_mb: number;
  scope: ScopeEntry[];
  staging_path?: string; // empty = the default (<first staging root>/<id>)
  storage_base?: string;
}

export interface KbList {
  can_create: boolean; // a platform administrator: may also set where files are kept
  mock: boolean;
  timezone: string;
  staging_roots: string[]; // allowed; the first is the default
  storage_roots: string[];
  copy_mode: "manual" | "after_sync";
  view_from: "staging" | "storage";
  items: Kb[];
}

const json = (body: unknown) => JSON.stringify(body);
const q = (params: Record<string, string>) => new URLSearchParams(params).toString();

export const listKbs = (t: string) => api<KbList>(t, "/knowledge-bases");
export const resolveLibrary = (t: string, url: string) =>
  api<Library>(t, "/knowledge-bases/resolve", { method: "POST", body: json({ url }) });
export const previewLibrary = (t: string, driveId: string) =>
  api<Preview>(t, `/knowledge-bases/preview?${q({ drive_id: driveId })}`);
/** One page of a folder; `next` is the cursor for the following page (null: that was all). */
export interface BrowsePage {
  items: Entry[];
  next: string | null;
}

const withCursor = (params: Record<string, string>, cursor?: string) => q(cursor ? { ...params, cursor } : params);

export const browseLibrary = (t: string, driveId: string, itemId: string, cursor?: string) =>
  api<BrowsePage>(t, `/knowledge-bases/browse?${withCursor({ drive_id: driveId, item_id: itemId }, cursor)}`);
/** Create a knowledge base with its approval evidence (at least one file). */
export function createKb(t: string, body: KbIn, approvals: File[]) {
  const form = new FormData();
  form.append("data", json(body));
  approvals.forEach((f) => form.append("approvals", f, f.name));
  return api<KbDetail>(t, "/knowledge-bases", { method: "POST", body: form });
}

export const getKb = (t: string, id: string) => api<KbDetail>(t, `/knowledge-bases/${id}`);
export const browseKb = (t: string, id: string, itemId: string, cursor?: string) =>
  api<BrowsePage>(t, `/knowledge-bases/${id}/browse?${withCursor({ item_id: itemId }, cursor)}`);
export const updateKb = (t: string, id: string, body: Partial<Omit<KbIn, "library_url">>) =>
  api<KbDetail>(t, `/knowledge-bases/${id}`, { method: "PATCH", body: json(body) });
export const deleteKb = (t: string, id: string) => api<void>(t, `/knowledge-bases/${id}`, { method: "DELETE" });
export const syncKb = (t: string, id: string) => api<KbDetail>(t, `/knowledge-bases/${id}/sync`, { method: "POST" });
export const listItems = (t: string, id: string) => api<Item[]>(t, `/knowledge-bases/${id}/items`);
export const itemFile = (t: string, id: string, itemId: string) =>
  apiBlob(t, `/knowledge-bases/${id}/items/${encodeURIComponent(itemId)}/file`);
export const listRuns = (t: string, id: string) => api<Run[]>(t, `/knowledge-bases/${id}/runs`);
export const getRun = (t: string, id: string, runId: string) => api<RunDetail>(t, `/knowledge-bases/${id}/runs/${runId}`);

/** "1.2 MB" */
export function bytes(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let v = n / 1024;
  let i = 0;
  while (v >= 1024 && i < units.length - 1) {
    v /= 1024;
    i++;
  }
  return `${v < 10 ? v.toFixed(1) : Math.round(v)} ${units[i]}`;
}

// --------------------------------------------------------------------------- approval evidence

/** One approval evidence file (kept in Data Hub's database, never copied to storage). */
export interface ApprovalFile {
  id: string;
  file_name: string;
  content_type: string;
  size: number;
  sha256: string;
  uploaded_by: string | null;
  uploaded_at: string;
}

/** What can be uploaded as approval evidence (the server checks it too), up to 25 MB each. */
export const APPROVAL_ACCEPT = ".pdf,.png,.jpg,.jpeg,.msg,.eml,.doc,.docx,.xls,.xlsx";
export const isApprovalFile = (name: string) => /\.(pdf|png|jpe?g|msg|eml|docx?|xlsx?)$/i.test(name);
export const approvalWrong = (names: string[]) =>
  `${names.join(", ")}: use PDF, PNG, JPG, Outlook email (.msg, .eml), Word or Excel files.`;

const approvalsPath = (id: string) => `/knowledge-bases/${id}/approvals`;
export const listApprovals = (t: string, id: string) => api<ApprovalFile[]>(t, approvalsPath(id));
export const approvalFile = (t: string, id: string, fileId: string) => apiBlob(t, `${approvalsPath(id)}/${fileId}/file`);
export function addApprovals(t: string, id: string, files: File[]) {
  const form = new FormData();
  files.forEach((f) => form.append("files", f, f.name));
  return api<ApprovalFile[]>(t, approvalsPath(id), { method: "POST", body: form });
}
export const removeApproval = (t: string, id: string, fileId: string) =>
  api<void>(t, `${approvalsPath(id)}/${fileId}`, { method: "DELETE" });

// --------------------------------------------------------------------------- sharing (members)

export type MemberRole = "OWNER" | "VIEWER";

/** Someone the knowledge base is shared with: a user or a managed group, as Owner or Viewer. */
export interface Member {
  id: number; // the grant
  principal_type: "USER" | "GROUP";
  principal: string; // LAN ID or group code
  principal_name: string;
  role: MemberRole;
  granted_by: string | null;
  granted_at: string;
}

/** A user or group it can be shared with (has a Data Hub account; doesn't have access yet). */
export interface Candidate {
  type: "USER" | "GROUP";
  id: string;
  name: string;
  detail: string;
}

export const ROLE_LABEL: Record<MemberRole, string> = { OWNER: "Owner", VIEWER: "Viewer" };

const membersPath = (id: string) => `/knowledge-bases/${id}/members`;
export const listMembers = (t: string, id: string) => api<Member[]>(t, membersPath(id));
export const memberCandidates = (t: string, id: string, q: string) =>
  api<Candidate[]>(t, `${membersPath(id)}/candidates?${new URLSearchParams({ q })}`);
export const shareKb = (t: string, id: string, who: Candidate, role: MemberRole) =>
  api<Member>(t, membersPath(id), {
    method: "POST",
    body: json(who.type === "USER" ? { lan_id: who.id, role } : { group: who.id, role }),
  });
export const changeMember = (t: string, id: string, grantId: number, role: MemberRole) =>
  api<Member>(t, `${membersPath(id)}/${grantId}`, { method: "PATCH", body: json({ role }) });
export const unshareKb = (t: string, id: string, grantId: number) =>
  api<void>(t, `${membersPath(id)}/${grantId}`, { method: "DELETE" });
