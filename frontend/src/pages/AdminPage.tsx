import { useState } from "react";
import { can } from "../api/access";
import type { ModulePageProps } from "../layouts/AppShell";
import { AuditTab } from "./admin/AuditTab";
import { RolesTab } from "./admin/RolesTab";
import { UsersTab } from "./admin/UsersTab";

type Tab = "users" | "roles" | "audit";

/** Each tab and the permission (at the Administration root) that shows it. */
const TABS: { key: Tab; label: string; permission: string }[] = [
  { key: "users", label: "Users", permission: "users.manage" },
  { key: "roles", label: "Roles", permission: "administration.use" },
  { key: "audit", label: "Audit", permission: "audit.view" },
];

export type AdminTabProps = ModulePageProps;

/** Administration: users, the role catalogue, and the audit trail. */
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
        {tab === "roles" && <RolesTab {...props} />}
        {tab === "audit" && <AuditTab {...props} />}
      </div>
    </div>
  );
}
