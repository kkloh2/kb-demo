/**
 * Access API: the caller's navigation and nodes, and (administrators) users, groups, systems,
 * roles, grants and the audit trail. For the UI only: the server checks every request.
 */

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

export interface UserUpsert {
  display_name: string;
  email: string | null;
  department: string;
  title: string;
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
  kind: "MANAGED" | "EVERYONE";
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

export const listUsers = (t: string, includeInactive = false) =>
  api<AdminUser[]>(t, `/users${includeInactive ? "?include_inactive=true" : ""}`);
export const upsertUser = (t: string, lanId: string, body: UserUpsert) =>
  api<AdminUser>(t, `/users/${seg(lanId)}`, { method: "PUT", body: json(body) });
export const deactivateUser = (t: string, lanId: string) =>
  api<AdminUser>(t, `/users/${seg(lanId)}/deactivate`, { method: "POST" });
export const reactivateUser = (t: string, lanId: string) =>
  api<AdminUser>(t, `/users/${seg(lanId)}/reactivate`, { method: "POST" });

export const listGroups = (t: string) => api<Group[]>(t, "/groups");
export const getGroup = (t: string, code: string) => api<GroupDetail>(t, `/groups/${seg(code)}`);
export const createGroup = (t: string, body: { name: string; code?: string; description: string; owners: string[] }) =>
  api<GroupDetail>(t, "/groups", { method: "POST", body: json(body) });
export const updateGroup = (t: string, code: string, body: { name?: string; description?: string }) =>
  api<GroupDetail>(t, `/groups/${seg(code)}`, { method: "PATCH", body: json(body) });
export const deleteGroup = (t: string, code: string) => api<void>(t, `/groups/${seg(code)}`, { method: "DELETE" });
export const setMember = (t: string, code: string, lanId: string, isOwner: boolean) =>
  api<GroupDetail>(t, `/groups/${seg(code)}/members/${seg(lanId)}`, { method: "PUT", body: json({ is_owner: isOwner }) });
export const removeMember = (t: string, code: string, lanId: string) =>
  api<void>(t, `/groups/${seg(code)}/members/${seg(lanId)}`, { method: "DELETE" });

export const listSystems = (t: string) => api<SystemRow[]>(t, "/systems");
export const listRoles = (t: string) => api<Catalog>(t, "/roles");
export const listGrants = (t: string, nodeId: number) => api<Grant[]>(t, `/nodes/${nodeId}/grants`);
export const addGrant = (t: string, nodeId: number, body: { lan_id?: string; group?: string; role: string }) =>
  api<Grant>(t, `/nodes/${nodeId}/grants`, { method: "POST", body: json(body) });
export const removeGrant = (t: string, nodeId: number, grantId: number) =>
  api<void>(t, `/nodes/${nodeId}/grants/${grantId}`, { method: "DELETE" });

export const listAudit = (t: string, filters: { lan_id?: string; action?: string; limit?: number } = {}) => {
  const q = new URLSearchParams(
    Object.entries(filters).filter(([, v]) => v !== undefined && v !== "") as [string, string][],
  ).toString();
  return api<AuditEvent[]>(t, `/audit${q ? `?${q}` : ""}`);
};
