/** Spaces: documents with a maker-checker life cycle (see backend app/spaces). */

import type { CheckStatus } from "./docChecker";
import type { Decision, RequestHistory } from "./approvals";
import { listQuery, type ListParams, type Page } from "./paging";
import { api, apiBlob } from "./http";

export { TEXT_MAX as DESCRIPTION_MAX } from "../components/TextArea";

export type SpaceRole = "OWNER" | "MAKER" | "CHECKER" | "VIEWER";
export const SPACE_ROLES: SpaceRole[] = ["OWNER", "MAKER", "CHECKER", "VIEWER"];
export const SPACE_ROLE_LABEL: Record<SpaceRole, string> = { OWNER: "Owner", MAKER: "Maker", CHECKER: "Checker", VIEWER: "Viewer" };

export interface MetadataPair {
  label: string;
  value: string;
}

export interface SpaceAccess {
  roles: SpaceRole[];
  manage: boolean; // change it, its metadata fields and sharing; delete it
  upload: boolean; // upload documents and edit their metadata
  in_progress: boolean; // sees documents that aren't approved yet
  versions: boolean; // sees every version of a document
}

export interface Space {
  id: string;
  node_id: number;
  name: string;
  description: string;
  created_by: string | null;
  created_at: string;
  updated_by: string | null;
  updated_at: string;
  published: number;
  in_progress: number;
  access: SpaceAccess;
}

export interface SpaceDetail extends Space {
  metadata: MetadataPair[];
}

export interface SpaceList extends Page<Space> {
  can_create: boolean; // a platform administrator: may create spaces and manage any of them
  stats: { spaces: number; published: number; in_progress: number; updated_24h: number }; // across all of them
}

const json = (body: unknown) => JSON.stringify(body);

export const listSpaces = (t: string, p: ListParams) => api<SpaceList>(t, `/spaces?${listQuery(p)}`);
export const getSpace = (t: string, id: string) => api<SpaceDetail>(t, `/spaces/${id}`);
export const createSpace = (t: string, body: { name: string; description: string; metadata: MetadataPair[] }) =>
  api<SpaceDetail>(t, "/spaces", { method: "POST", body: json(body) });
export const updateSpace = (t: string, id: string, body: { name?: string; description?: string }) =>
  api<SpaceDetail>(t, `/spaces/${id}`, { method: "PATCH", body: json(body) });
export const setSpaceMetadata = (t: string, id: string, pairs: MetadataPair[]) =>
  api<SpaceDetail>(t, `/spaces/${id}/metadata`, { method: "PUT", body: json(pairs) });
export const deleteSpace = (t: string, id: string) => api<void>(t, `/spaces/${id}`, { method: "DELETE" });

// --------------------------------------------------------------------------- sharing

export interface SpaceMember {
  principal_type: "USER" | "GROUP";
  principal: string; // LAN ID or group code
  principal_name: string;
  roles: SpaceRole[];
  granted_by: string | null;
  granted_at: string;
}

export interface Candidate {
  type: "USER" | "GROUP";
  id: string;
  name: string;
  detail: string;
  size: number | null; // a group's member count (null for a user)
}

type Who = { type: "USER" | "GROUP"; id: string };
const whoBody = (who: Who, roles: SpaceRole[]) =>
  json(who.type === "USER" ? { lan_id: who.id, roles } : { group: who.id, roles });

export interface MemberPage extends Page<SpaceMember> {
  owners: number; // in all (the last one can't be removed)
}
export const listSpaceMembers = (t: string, id: string, p: ListParams, role = "", type: "" | Candidate["type"] = "") =>
  api<MemberPage>(t, `/spaces/${id}/members?${listQuery(p, { role, type })}`);
export const spaceCandidates = (t: string, id: string, p: ListParams, type: "" | Candidate["type"] = "") =>
  api<Page<Candidate>>(t, `/spaces/${id}/members/candidates?${listQuery(p, { type })}`);
/** Add users and groups to the space, each with these roles: all of them, or none. */
export const addSpaceMembers = (t: string, id: string, people: Who[], roles: SpaceRole[]) =>
  api<SpaceMember[]>(t, `/spaces/${id}/members`, {
    method: "POST",
    body: json({ people: people.map((w) => (w.type === "USER" ? { lan_id: w.id } : { group: w.id })), roles }),
  });
export const setSpaceRoles = (t: string, id: string, who: Who, roles: SpaceRole[]) =>
  api<SpaceMember[]>(t, `/spaces/${id}/members`, { method: "PUT", body: whoBody(who, roles) });

// --------------------------------------------------------------------------- documents

export type DocumentStatus = "draft" | "pending_approval" | "changes_requested" | "approved" | "rejected";

export const STATUS_LABEL: Record<DocumentStatus, string> = {
  draft: "Draft",
  pending_approval: "Pending approval",
  changes_requested: "Changes requested",
  approved: "Approved",
  rejected: "Rejected",
};

export interface MetadataEntry {
  field_id: string;
  label: string;
  value: string | null; // null: the maker removed the field
  state: "inherited" | "overridden" | "removed" | "own" | "suggested";
  space_value: string | null; // for overridden / removed: the space's current value
  space_field: boolean;
  overridable: boolean;
}

export interface SpaceDocument {
  id: string;
  space_id: string;
  folder: string;
  filename: string;
  content_type: string | null;
  size_bytes: number;
  status: DocumentStatus;
  maker: string | null;
  maker_name: string | null;
  created_at: string;
  updated_at: string;
  submitted_at: string | null;
  metadata: MetadataEntry[];
  actions: { submit: boolean; edit: boolean; delete: boolean; discard: boolean; new_version: boolean; versions: boolean };
  version: number;
  uploaded_at: string;
  latest: boolean;
  approved_version: number | null;
  outcome: "new" | "replaced" | "version" | null;
  last_decision: { decision: Decision; comment: string | null; decided_by: string | null; decided_at: string } | null;
  /** The document check of the version shown (PDF and PowerPoint files only); its report: spaceDocCheck. */
  check: { status: CheckStatus; score: number | null; grade: string | null; finished_at: string | null } | null;
}

export interface DocumentVersion {
  number: number;
  filename: string;
  content_type: string | null;
  size_bytes: number;
  status: DocumentStatus;
  uploaded_by: string | null;
  uploaded_by_name: string | null;
  created_at: string;
  superseded_at: string | null;
  discarded_at: string | null;
  restored_from: number | null;
  latest: boolean;
  approved: boolean;
  can_restore: boolean;
}

export interface MetadataUpdate {
  inherited: { field_id: string; state: "inherit" | "override" | "remove"; value: string | null }[];
  own: MetadataPair[];
}

const docs = (id: string) => `/spaces/${id}/documents`;

export interface DocumentPage extends Page<SpaceDocument> {
  subfolders: string[]; // browsing a folder: its subfolders' names
  facets: { label: string; values: { value: string; count: number }[] }[]; // Published: metadata filters
  folders: string[]; // every folder path in the list
}

export interface DocumentFilters {
  view: "published" | "in_progress";
  folder?: string | null; // browse this folder (null: no browsing)
  status?: string;
  meta?: Record<string, string>; // label -> value
}

export function listDocuments(t: string, id: string, p: ListParams, f: DocumentFilters) {
  const query = new URLSearchParams(listQuery(p, { view: f.view, status: f.status }));
  if (f.folder !== null && f.folder !== undefined) query.set("folder", f.folder);
  for (const [label, value] of Object.entries(f.meta ?? {})) query.append("meta", `${label}=${value}`);
  return api<DocumentPage>(t, `${docs(id)}?${query}`);
}
export const getDocument = (t: string, id: string, docId: string, published = false) =>
  api<SpaceDocument>(t, `${docs(id)}/${docId}${published ? "?published=true" : ""}`);
export const documentFile = (t: string, id: string, docId: string, published = false) =>
  apiBlob(t, `${docs(id)}/${docId}/file${published ? "?published=true" : ""}`);
export const versionFile = (t: string, id: string, docId: string, n: number) =>
  apiBlob(t, `${docs(id)}/${docId}/versions/${n}/file`);
export const listVersions = (t: string, id: string, docId: string) =>
  api<DocumentVersion[]>(t, `${docs(id)}/${docId}/versions`);
export const updateDocumentMetadata = (t: string, id: string, docId: string, body: MetadataUpdate) =>
  api<SpaceDocument>(t, `${docs(id)}/${docId}/metadata`, { method: "PUT", body: json(body) });
export const deleteDocuments = (t: string, id: string, ids: string[]) =>
  api<void>(t, `${docs(id)}/delete`, { method: "POST", body: json({ ids }) });
export const restoreVersion = (t: string, id: string, docId: string, n: number) =>
  api<SpaceDocument>(t, `${docs(id)}/${docId}/versions/${n}/restore`, { method: "POST" });
export const discardVersion = (t: string, id: string, docId: string) =>
  api<SpaceDocument>(t, `${docs(id)}/${docId}/discard-version`, { method: "POST" });

/** Send documents for approval, all or none. `expected`: the status each was in when the person looked. */
export const submitDocuments = (t: string, id: string, items: SpaceDocument[]) =>
  api<SpaceDocument[]>(t, `${docs(id)}/submit`, {
    method: "POST",
    body: json({ ids: items.map((d) => d.id), expected: Object.fromEntries(items.map((d) => [d.id, d.status])) }),
  });
export const documentHistory = (t: string, id: string, docId: string) =>
  api<RequestHistory[]>(t, `${docs(id)}/${docId}/history`);

/** Upload files; `path` is each one's place in the space ("Policies/2026/a.pdf"). */
export function uploadDocuments(t: string, id: string, files: { file: File; path: string }[]) {
  const form = new FormData();
  for (const { file, path } of files) {
    form.append("files", file, file.name);
    form.append("paths", path);
  }
  return api<SpaceDocument[]>(t, docs(id), { method: "POST", body: form });
}

/** Must match the server's spaces_allowed_extensions; anything else in a folder is left out. */
export const ALLOWED = [".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx", ".ppt", ".csv", ".txt", ".md"];
export const extOf = (name: string) => (name.includes(".") ? name.slice(name.lastIndexOf(".")).toLowerCase() : "");

/** "Policies / 2026", or "Top level". */
export const folderLabel = (folder: string) => (folder ? folder.split("/").join(" / ") : "Top level");
export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

// --------------------------------------------------------------------------- connected knowledge bases

/** A knowledge base connected to the space: read-only there. `can_open`: you can view it yourself. */
export interface ConnectedKb {
  kb_id: string;
  name: string;
  site_name: string;
  library_name: string;
  files: number;
  sync_status: string;
  running: boolean;
  last_sync_at: string | null;
  connected_by: string | null;
  connected_at: string;
  can_open: boolean;
}

export interface KbCandidate {
  kb_id: string;
  name: string;
  site_name: string;
  library_name: string;
  updated_at: string;
  last_sync_at: string | null;
}

export const listConnectedKbs = (t: string, id: string, p: ListParams) =>
  api<Page<ConnectedKb>>(t, `/spaces/${id}/knowledge-bases?${listQuery(p)}`);
export const kbCandidates = (t: string, id: string, p: ListParams) =>
  api<Page<KbCandidate>>(t, `/spaces/${id}/knowledge-bases/candidates?${listQuery(p)}`);
/** Connect knowledge bases to the space: all of them, or none. */
export const connectKbs = (t: string, id: string, kbIds: string[]) =>
  api<void>(t, `/spaces/${id}/knowledge-bases`, { method: "POST", body: json({ kb_ids: kbIds }) });
export const disconnectKb = (t: string, id: string, kbId: string) =>
  api<void>(t, `/spaces/${id}/knowledge-bases/${kbId}`, { method: "DELETE" });
