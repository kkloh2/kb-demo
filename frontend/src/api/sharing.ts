/** Sharing something as Owner or Viewer (knowledge bases, domains, data products): the same endpoints
 *  under each one's `…/members` path (see components/UsersPanel). */

import { listQuery, type ListParams, type Page } from "./paging";
import { api } from "./http";

export type MemberRole = "OWNER" | "VIEWER";

/** Someone it's shared with: a user or a group, as Owner or Viewer. */
export interface Member {
  id: number; // the grant
  principal_type: "USER" | "GROUP";
  principal: string; // LAN ID or group code
  principal_name: string;
  role: MemberRole;
  granted_by: string | null;
  granted_at: string;
}

/** A user or group it can be shared with (has a portal account; doesn't have access yet). */
export interface Candidate {
  type: "USER" | "GROUP";
  id: string;
  name: string;
  detail: string;
  size: number | null; // a group's member count (null for a user)
}

export interface MemberPage extends Page<Member> {
  owners: number; // in all (the last one can't be removed)
}

export const ROLE_LABEL: Record<MemberRole, string> = { OWNER: "Owner", VIEWER: "Viewer" };

/** The sharing calls for the members at `path`, e.g. /knowledge-bases/{id}/members. */
export function sharing(t: string, path: string) {
  return {
    list: (p: ListParams, role = "", type: "" | Candidate["type"] = "") =>
      api<MemberPage>(t, `${path}?${listQuery(p, { role, type })}`),
    candidates: (p: ListParams, type: "" | Candidate["type"] = "") =>
      api<Page<Candidate>>(t, `${path}/candidates?${listQuery(p, { type })}`),
    /** Share with users and groups, each with this role: all of them, or none. */
    share: (people: { type: Candidate["type"]; id: string }[], role: MemberRole) =>
      api<Member[]>(t, path, {
        method: "POST",
        body: JSON.stringify({ people: people.map((w) => (w.type === "USER" ? { lan_id: w.id } : { group: w.id })), role }),
      }),
    change: (grantId: number, role: MemberRole) =>
      api<Member>(t, `${path}/${grantId}`, { method: "PATCH", body: JSON.stringify({ role }) }),
    unshare: (grantId: number) => api<void>(t, `${path}/${grantId}`, { method: "DELETE" }),
  };
}
export type Sharing = ReturnType<typeof sharing>;
