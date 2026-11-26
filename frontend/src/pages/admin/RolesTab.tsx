import { useEffect, useState } from "react";
import { listRoles, type Catalog } from "../../api/access";
import { SortHeader, useSort } from "../../components/Sort";
import type { AdminTabProps } from "../AdminPage";
import { ErrorMessage, useErrors } from "../../components/common";

const LEVEL: Record<string, string> = { ROOT: "System" };

/** The role catalogue: defined in code, read-only here. */
export function RolesTab({ token, onSessionEnded }: AdminTabProps) {
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  useEffect(() => {
    listRoles(token).then(setCatalog).catch(fail);
  }, [token, fail]);

  const { sorted, sort, toggle } = useSort(
    catalog?.roles ?? [],
    {
      role: { value: (r) => r.name },
      held: { value: (r) => `${r.system} ${r.node_type === "ROOT" ? "" : r.node_type}` },
    },
    { key: "held", dir: "asc" },
  );

  return (
    <section className="panel" aria-labelledby="roles-title">
      <div className="panel__head">
        <div>
          <h2 id="roles-title" className="panel__title">
            Roles
          </h2>
        </div>
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : catalog === null ? (
        <p className="admin-message">Loading roles…</p>
      ) : (
        <table className="data-table data-table--wrap">
          <colgroup>
            <col style={{ width: "20%" }} />
            <col style={{ width: "16%" }} />
            <col style={{ width: "28%" }} />
            <col />
          </colgroup>
          <thead>
            <tr>
              <SortHeader label="Role" sortKey="role" sort={sort} onSort={toggle} />
              <SortHeader label="Held on" sortKey="held" sort={sort} onSort={toggle} />
              <SortHeader label="Description" sort={sort} onSort={toggle} />
              <SortHeader label="Permissions" sort={sort} onSort={toggle} />
            </tr>
          </thead>
          <tbody>
            {sorted.map((r) => (
              <tr key={`${r.system}/${r.node_type}/${r.code}`}>
                <td>
                  <div className="person">
                    <span className="person__name">{r.name}</span>
                    <span className="person__id">{r.code}</span>
                  </div>
                </td>
                <td>
                  {r.system}
                  <div className="person__id">{LEVEL[r.node_type] ?? r.node_type}</div>
                </td>
                <td className="muted">{r.description}</td>
                <td>
                  {r.permissions.map((p) => (
                    <span key={p} className="code code--chip">
                      {p}
                    </span>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
