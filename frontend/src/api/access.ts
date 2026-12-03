/**
 * Access API: the caller's navigation and nodes, and (administrators) users, groups, systems,
 * roles, grants and the audit trail. For the UI only: the server checks every request.
 */

import { listQuery, type ListParams, type Page } from "./paging";
import { api } from "./http";

// --------------------------------------------------------------------------- me

export interface Module {
  code: string; // e.g. "ADMINISTRATION"
  name: string;
  icon: string;
  node_id: number; // the system's root node
}

export interface NodeAccess {
  node_id: number;
  system: string;
  node_type: string; // "ROOT", ...
  name: string;
  roles: string[];
  permissions: string[];
}

export interface MyAccess {
  lan_id: string;
  modules: Module[]; // the navigation panel, in order
  nodes: NodeAccess[]; // every node where the caller holds a role
}

/** Does the caller hold the permission on the node? */
export const can = (a: MyAccess | null, permission: string, nodeId: number | undefined) =>
  !!a?.nodes.some((n) => n.node_id === nodeId && n.permissions.includes(permission));

// --------------------------------------------------------------------------- users

export type UserStatus = "ACTIVE" | "INACTIVE";

export interface AdminUser {
  lan_id: string;
  display_name: string;
  email: string | null;
  department: string; // from the directory at sign-in; grants no access
  title: string;
  status: UserStatus;
  deactivated_at: string | null;
  last_login_at: string | null;
  created_at: string;
}

export interface Grant {
  id: number;
  node_id: number;
  system: string;
  node_type: string;
  node_name: string;
  role: string;
  principal_type: "USER" | "GROUP";
  principal: string; // LAN ID or group code
  principal_name: string;
  source: "MANUAL" | "AUTO" | "BOOTSTRAP";
  granted_by: string | null;
  granted_at: string;
  expires_at: string | null;
}

// --------------------------------------------------------------------------- groups

export interface Group {
  code: string;
  name: string;
  kind: "MANAGED" | "EVERYONE" | "ADMINS"; // ADMINS: the built-in Admin group (administrators of every system)
  description: string;
  member_count: number | null; // null for EVERYONE
  can_manage: boolean;
}

export interface Member {
  lan_id: string;
  display_name: string;
  status: UserStatus;
  is_owner: boolean;
  added_at: string;
}

export interface GroupDetail extends Group {
  members: Member[];
}

// --------------------------------------------------------------------------- systems, roles, audit

export interface SystemRow {
  code: string;
  name: string;
  icon: string;
  nav_order: number;
  in_nav: boolean;
  root_node_id: number;
  levels: Record<string, string | null>;
}

export interface RoleRow {
  system: string;
  node_type: string;
  code: string;
  name: string;
  description: string;
  permissions: string[];
}

export interface Catalog {
  roles: RoleRow[];
  permissions: { system: string; code: string; name: string }[];
}

export interface AuditEvent {
  id: number;
  at: string;
  actor: string | null; // null = the system
  action: string;
  system: string | null;
  node_id: number | null;
  target_type: string | null;
  target_id: string | null;
  details: Record<string, unknown>;
}

// --------------------------------------------------------------------------- calls

const seg = encodeURIComponent;
const json = (body: unknown) => JSON.stringify(body);

export const myAccess = (t: string) => api<MyAccess>(t, "/me/access");

export const listUsers = (t: string, p: ListParams, includeInactive = false) =>
  api<Page<AdminUser>>(t, `/users?${listQuery(p, { include_inactive: includeInactive })}`);
export const deactivateUser = (t: string, lanId: string) =>
  api<AdminUser>(t, `/users/${seg(lanId)}/deactivate`, { method: "POST" });
export const reactivateUser = (t: string, lanId: string) =>
  api<AdminUser>(t, `/users/${seg(lanId)}/reactivate`, { method: "POST" });

export const listGroups = (t: string, p: ListParams) => api<Page<Group>>(t, `/groups?${listQuery(p)}`);
export const getGroup = (t: string, code: string) => api<GroupDetail>(t, `/groups/${seg(code)}`);
export const createGroup = (t: string, body: { name: string; code?: string; description: string; owners: string[] }) =>
  api<GroupDetail>(t, "/groups", { method: "POST", body: json(body) });
export const updateGroup = (t: string, code: string, body: { name?: string; description?: string }) =>
  api<GroupDetail>(t, `/groups/${seg(code)}`, { method: "PATCH", body: json(body) });
export const deleteGroup = (t: string, code: string) => api<void>(t, `/groups/${seg(code)}`, { method: "DELETE" });
export const setMember = (t: string, code: string, lanId: string, isOwner: boolean) =>
  api<GroupDetail>(t, `/groups/${seg(code)}/members/${seg(lanId)}`, { method: "PUT", body: json({ is_owner: isOwner }) });
export interface MemberCandidate {
  lan_id: string;
  display_name: string;
  department: string;
}
/** Active users who could be added to the group, a page at a time. */
export const groupCandidates = (t: string, code: string, p: ListParams) =>
  api<Page<MemberCandidate>>(t, `/groups/${seg(code)}/candidates?${listQuery(p)}`);
/** Add several users as members: all of them, or none. */
export const addMembers = (t: string, code: string, lanIds: string[]) =>
  api<GroupDetail>(t, `/groups/${seg(code)}/members`, { method: "POST", body: json({ lan_ids: lanIds }) });
export const removeMember = (t: string, code: string, lanId: string) =>
  api<void>(t, `/groups/${seg(code)}/members/${seg(lanId)}`, { method: "DELETE" });

export const listSystems = (t: string) => api<SystemRow[]>(t, "/systems");
export const listRoles = (t: string) => api<Catalog>(t, "/roles");

/** Where someone's access comes from: their groups, and every grant that counts for them. */
export interface UserGrant extends Grant {
  via: string; // "direct", or the code of the group it comes through
  via_name: string;
  active: boolean; // false when expired or the user is inactive
}
export interface UserAccess {
  user: AdminUser;
  modules: string[];
  groups: { code: string; name: string; is_owner: boolean }[];
  grants: UserGrant[];
}
export const userAccess = (t: string, lanId: string) => api<UserAccess>(t, `/users/${seg(lanId)}/access`);
export const listGrants = (t: string, nodeId: number) => api<Grant[]>(t, `/nodes/${nodeId}/grants`);
export const addGrant = (t: string, nodeId: number, body: { lan_id?: string; group?: string; role: string }) =>
  api<Grant>(t, `/nodes/${nodeId}/grants`, { method: "POST", body: json(body) });
export const removeGrant = (t: string, nodeId: number, grantId: number) =>
  api<void>(t, `/nodes/${nodeId}/grants/${grantId}`, { method: "DELETE" });

export interface AuditPage extends Page<AuditEvent> {
  actions: string[]; // every action in the trail, for the filter
}

/** A page of the audit trail; q searches the actor's LAN ID. */
export const listAudit = (t: string, p: ListParams, filters: { action?: string; lan_id?: string; node_id?: number } = {}) =>
  api<AuditPage>(t, `/audit?${listQuery(p, filters)}`);
