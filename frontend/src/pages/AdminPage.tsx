import type { ReactNode } from "react";
import { can, type Module, type MyAccess } from "../api/access";
import type { ModulePageProps } from "../layouts/AppShell";
import { AuditTab } from "./admin/AuditTab";
import { GroupsTab } from "./admin/GroupsTab";
import { RolesTab } from "./admin/RolesTab";
import { UsersTab } from "./admin/UsersTab";
import { WorkflowsTab } from "./admin/WorkflowsTab";

export type AdminTabProps = ModulePageProps;

/** Administration's sections, each its own page under Governance in the navigation, with the permission
 *  (at the Administration root) that shows it. */
export const ADMIN_SECTIONS: { key: string; label: string; permission: string; render: (p: AdminTabProps) => ReactNode }[] = [
  { key: "ADMIN_USERS", label: "Users", permission: "users.manage", render: (p) => <UsersTab {...p} /> },
  { key: "ADMIN_GROUPS", label: "Groups", permission: "groups.manage", render: (p) => <GroupsTab {...p} /> },
  { key: "ADMIN_ROLES", label: "Roles", permission: "administration.use", render: (p) => <RolesTab {...p} /> },
  { key: "ADMIN_WORKFLOWS", label: "Workflows", permission: "workflows.manage", render: (p) => <WorkflowsTab {...p} /> },
  { key: "ADMIN_AUDIT", label: "Audit", permission: "audit.view", render: (p) => <AuditTab {...p} /> },
];

/** The sections the person may open. */
export const adminSections = (access: MyAccess, module: Module) =>
  ADMIN_SECTIONS.filter((s) => can(access, s.permission, module.node_id));

/** One section of Administration: users, groups (Everyone, Admin and managed ones), the role catalogue,
 *  approval workflows, or the audit trail. */
export function AdminSectionPage({ section, ...props }: AdminTabProps & { section: string }) {
  const s = adminSections(props.access, props.module).find((x) => x.key === section);
  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">{s?.label ?? "Administration"}</h1>
      </div>
      {s ? s.render(props) : <p className="page__lede">You don't have access to this page.</p>}
    </div>
  );
}
