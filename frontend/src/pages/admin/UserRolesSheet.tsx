import { useEffect, useState } from "react";
import { listRoles, userAccess, type AdminUser, type UserAccess } from "../../api/access";
import { ApiError } from "../../api/http";
import { Alert, when } from "../../components/common";
import { UsersIcon } from "../../components/Icons";
import { SideSheet } from "../../components/SideSheet";
import { SortHeader, useSort } from "../../components/Sort";

const LEVEL: Record<string, string> = { ROOT: "SYSTEM" };

/**
 * One user's roles in the side sheet: the groups they're in, and every role they hold, where, and
 * how (directly or through a group). Read-only; roles are given on each system's own page.
 */
export function UserRolesSheet({ token, user, onClose, onSessionEnded }: {
  token: string;
  user: AdminUser;
  onClose: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const [access, setAccess] = useState<UserAccess | null>(null);
  const [names, setNames] = useState<Map<string, string>>(new Map()); // system/level/code -> role name
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const fail = (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
      else setError(e instanceof Error ? e.message : "Couldn't load their roles.");
    };
    userAccess(token, user.lan_id).then(setAccess).catch(fail);
    listRoles(token)
      .then((c) => setNames(new Map(c.roles.map((r) => [`${r.system}/${r.node_type}/${r.code}`, r.name]))))
      .catch(() => {}); // codes are shown instead
    // The sheet is keyed per user.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const roleName = (system: string, level: string, code: string) => names.get(`${system}/${level}/${code}`) ?? code;
  const { sorted, sort, toggle } = useSort(
    access?.grants ?? [],
    {
      system: { value: (g) => `${g.system} ${g.node_type === "ROOT" ? "" : g.node_name}` },
      role: { value: (g) => roleName(g.system, g.node_type, g.role) },
      via: { value: (g) => (g.via === "direct" ? "" : g.via_name) },
      granted: { value: (g) => g.granted_at, desc: true },
    },
    { key: "system", dir: "asc" },
  );

  return (
    <SideSheet title={`${user.display_name} (${user.lan_id})`} icon={<UsersIcon />} onClose={onClose}>
      <div className="doc-sheet">
        <Alert onClose={() => setError(null)}>{error}</Alert>
        {!access && !error ? (
          <p className="admin-message">Loading…</p>
        ) : access ? (
          <>
            <section className="doc-sheet__section" aria-labelledby="user-groups-title">
              <div className="doc-sheet__head">
                <h3 id="user-groups-title" className="doc-sheet__title">
                  {`Groups (${access.groups.length})`}
                </h3>
              </div>
              {access.groups.length === 0 ? (
                <p className="admin-message">In no groups.</p>
              ) : (
                <table className="data-table">
                  <colgroup>
                    <col />
                    <col style={{ width: "30%" }} />
                    <col style={{ width: "110px" }} />
                  </colgroup>
                  <thead>
                    <tr>
                      <th scope="col">Group</th>
                      <th scope="col">Code</th>
                      <th scope="col">Membership</th>
                    </tr>
                  </thead>
                  <tbody>
                    {access.groups.map((g) => (
                      <tr key={g.code}>
                        <td className="truncate">{g.name}</td>
                        <td className="truncate muted">{g.code}</td>
                        <td>{g.is_owner ? "Owner" : "Member"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>

            <section className="doc-sheet__section" aria-labelledby="user-roles-title">
              <div className="doc-sheet__head">
                <h3 id="user-roles-title" className="doc-sheet__title">
                  {`Roles (${access.grants.length})`}
                </h3>
              </div>
              {access.grants.length === 0 ? (
                <p className="admin-message">Holds no roles.</p>
              ) : (
                <table className="data-table">
                  <colgroup>
                    <col style={{ width: "28%" }} />
                    <col style={{ width: "21%" }} />
                    <col />
                    <col style={{ width: "180px" }} />
                  </colgroup>
                  <thead>
                    <tr>
                      <SortHeader label="Held on" sortKey="system" sort={sort} onSort={toggle} />
                      <SortHeader label="Role" sortKey="role" sort={sort} onSort={toggle} />
                      <SortHeader label="Through" sortKey="via" sort={sort} onSort={toggle} />
                      <SortHeader label="Granted" sortKey="granted" sort={sort} onSort={toggle} />
                    </tr>
                  </thead>
                  <tbody>
                    {sorted.map((g) => (
                      <tr key={`${g.id}:${g.via}`} className={g.active ? undefined : "row--inactive"}>
                        <td>
                          <div className="person">
                            <span className="person__name">{g.node_type === "ROOT" ? g.system : g.node_name}</span>
                            <span className="person__id">{g.node_type === "ROOT" ? LEVEL.ROOT : `${g.system} · ${g.node_type}`}</span>
                          </div>
                        </td>
                        <td>
                          <div className="person">
                            <span className="person__name">{roleName(g.system, g.node_type, g.role)}</span>
                            <span className="person__id">{g.active ? g.role : `${g.role} · not in effect`}</span>
                          </div>
                        </td>
                        <td className="truncate">{g.via === "direct" ? "Direct" : `Group: ${g.via_name}`}</td>
                        <td>
                          <div className="person">
                            <span className="person__name">{when(g.granted_at)}</span>
                            <span className="person__id">{g.granted_by ?? (g.source === "BOOTSTRAP" ? "Start-up" : "System")}</span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </section>
          </>
        ) : null}
      </div>
    </SideSheet>
  );
}
