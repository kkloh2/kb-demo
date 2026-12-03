import { useState } from "react";
import {
  deactivateUser,
  listUsers,
  reactivateUser,
  type AdminUser,
} from "../../api/access";
import { EyeIcon, SearchIcon, UserCheckIcon, UserOffIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";
import type { AdminTabProps } from "../AdminPage";
import { UserRolesSheet } from "./UserRolesSheet";
import "../../styles/spaces.css";
import { Confirm, ErrorMessage, Notice, StatusBadge, useErrors, when } from "../../components/common";

const COLUMNS = {
  lan_id: {},
  name: {},
  department: {},
  title: {},
  email: {},
  status: {},
  last_login: { desc: true },
};

type Toggling = { user: AdminUser; to: "deactivate" | "reactivate" } | null;

export function UsersTab({ token, user: me, onAccessChanged, onSessionEnded }: AdminTabProps) {
  const [toggling, setToggling] = useState<Toggling>(null);
  const [viewing, setViewing] = useState<AdminUser | null>(null); // whose roles are open in the side sheet
  const [notice, setNotice] = useState<string | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  // Everyone, active or not (Status shows which); paged, searched and sorted on the server.
  const list = useServerList((p) => listUsers(token, p, true), COLUMNS, { key: "lan_id", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;
  const load = list.reload;

  return (
    <section className="panel" aria-label="Users">

      <Notice onClose={() => setNotice(null)}>{notice}</Notice>

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder="Search by LAN ID or name"
            aria-label="Search by LAN ID or name" />
        </label>
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading users…</p>
      ) : list.total === 0 ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col style={{ width: "11%" }} />
              <col style={{ width: "15%" }} />
              <col style={{ width: "15%" }} />
              <col style={{ width: "15%" }} />
              <col />
              <col style={{ width: "120px" }} />
              <col style={{ width: "170px" }} />
              <col style={{ width: "96px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="LAN ID" sortKey="lan_id" sort={sort} onSort={toggle} />
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Department" sortKey="department" sort={sort} onSort={toggle} />
                <SortHeader label="Title" sortKey="title" sort={sort} onSort={toggle} />
                <SortHeader label="Email" sortKey="email" sort={sort} onSort={toggle} />
                <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                <SortHeader label="Last sign-in" sortKey="last_login" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => (
                <tr key={u.lan_id} className={[u.status === "INACTIVE" ? "row--inactive" : "", viewing?.lan_id === u.lan_id ? "row--selected" : ""].join(" ").trim() || undefined}>
                  <td className="truncate">{u.lan_id}</td>
                  <td className="truncate">{u.display_name}</td>
                  <td className="truncate">{u.department || <span className="muted">—</span>}</td>
                  <td className="truncate">{u.title || <span className="muted">—</span>}</td>
                  <td className="truncate">{u.email ?? <span className="muted">—</span>}</td>
                  <td>
                    <StatusBadge status={u.status} />
                  </td>
                  <td className="muted">{u.last_login_at ? when(u.last_login_at) : "Never"}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`View the roles of ${u.display_name}`}
                      onClick={() => setViewing(u)}>
                      <EyeIcon />
                    </button>
                    {u.lan_id === me.username ? (
                      <button type="button" className="row-btn" disabled aria-label="You can't deactivate yourself">
                        <UserOffIcon />
                      </button>
                    ) : u.status === "ACTIVE" ? (
                      <button type="button" className="row-btn row-btn--danger" aria-label={`Deactivate ${u.display_name}`} onClick={() => setToggling({ user: u, to: "deactivate" })}>
                        <UserOffIcon />
                      </button>
                    ) : (
                      <button type="button" className="row-btn" aria-label={`Reactivate ${u.display_name}`} onClick={() => setToggling({ user: u, to: "reactivate" })}>
                        <UserCheckIcon />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager {...pager} />
        </>
      )}

      <Modal
        open={toggling !== null}
        title={toggling?.to === "deactivate" ? "Deactivate user" : "Reactivate user"}
        onClose={() => setToggling(null)}
      >
        {toggling && (
          <Confirm
            danger={toggling.to === "deactivate"}
            message={
              toggling.to === "deactivate" ? (
                <>
                  Deactivate <strong>{toggling.user.display_name}</strong> ({toggling.user.lan_id})? They're signed out
                  now and can't sign in again. Their groups and access are kept, but count for nothing until they're
                  reactivated.
                </>
              ) : (
                <>
                  Reactivate <strong>{toggling.user.display_name}</strong> ({toggling.user.lan_id})? They can sign in
                  again, with the groups and access they had.
                </>
              )
            }
            confirmLabel={toggling.to === "deactivate" ? "Deactivate" : "Reactivate"}
            icon={toggling.to === "deactivate" ? <UserOffIcon /> : <UserCheckIcon />}
            busyLabel={toggling.to === "deactivate" ? "Deactivating…" : "Reactivating…"}
            onCancel={() => setToggling(null)}
            onConfirm={async () => {
              const { user, to } = toggling;
              await (to === "deactivate" ? deactivateUser : reactivateUser)(token, user.lan_id);
              setToggling(null);
              setNotice(`${to === "deactivate" ? "Deactivated" : "Reactivated"} ${user.display_name} (${user.lan_id}).`);
              load();
              onAccessChanged();
            }}
          />
        )}
      </Modal>
      {viewing && (
        <UserRolesSheet key={viewing.lan_id} token={token} user={viewing} onClose={() => setViewing(null)}
          onSessionEnded={onSessionEnded} />
      )}
    </section>
  );
}
