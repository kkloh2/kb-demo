import { useState } from "react";
import { can } from "../api/access";
import type { ModulePageProps } from "../layouts/AppShell";
import { AuditTab } from "./admin/AuditTab";
import { GroupsTab } from "./admin/GroupsTab";
import { RolesTab } from "./admin/RolesTab";
import { UsersTab } from "./admin/UsersTab";
import { WorkflowsTab } from "./admin/WorkflowsTab";

type Tab = "users" | "groups" | "roles" | "workflows" | "audit";

/** Each tab and the permission (at the Administration root) that shows it. */
const TABS: { key: Tab; label: string; permission: string }[] = [
  { key: "users", label: "Users", permission: "users.manage" },
  { key: "groups", label: "Groups", permission: "groups.manage" },
  { key: "roles", label: "Roles", permission: "administration.use" },
  { key: "workflows", label: "Workflows", permission: "workflows.manage" },
  { key: "audit", label: "Audit", permission: "audit.view" },
];

export type AdminTabProps = ModulePageProps;

/** Administration: users, groups (Everyone, Admin and managed ones), the role catalogue, approval
 *  workflows, and the audit trail. */
export function AdminPage(props: AdminTabProps) {
  const tabs = TABS.filter((t) => can(props.access, t.permission, props.module.node_id));
  const [chosen, setChosen] = useState<Tab | null>(null);
  const tab = tabs.find((t) => t.key === chosen)?.key ?? tabs[0]?.key;

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Administration</h1>
      </div>

      <div className="tabs" role="tablist" aria-label="Administration">
        {tabs.map((t) => (
          <button
            key={t.key}
            type="button"
            role="tab"
            id={`tab-${t.key}`}
            aria-selected={tab === t.key}
            aria-controls={`panel-${t.key}`}
            className="tab"
            onClick={() => setChosen(t.key)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`}>
        {tab === "users" && <UsersTab {...props} />}
        {tab === "groups" && <GroupsTab {...props} />}
        {tab === "roles" && <RolesTab {...props} />}
        {tab === "workflows" && <WorkflowsTab {...props} />}
        {tab === "audit" && <AuditTab {...props} />}
      </div>
    </div>
  );
}
