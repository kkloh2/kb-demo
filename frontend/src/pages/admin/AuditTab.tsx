import { useState } from "react";
import { listAudit, type AuditEvent } from "../../api/access";
import { SearchIcon } from "../../components/Icons";
import { Pager } from "../../components/Pager";
import { Select } from "../../components/Select";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";
import type { AdminTabProps } from "../AdminPage";
import { ErrorMessage, useErrors, when } from "../../components/common";

/** Readable one-line summary of an event's details. */
function summary(e: AuditEvent): string {
  const d = e.details;
  const parts: string[] = [];
  const who = d.user ?? d.group_name ?? d.group;
  if (d.role) parts.push(String(d.role));
  if (who) parts.push(`${d.role ? "for " : ""}${who}`);
  if (d.node_name) parts.push(`on ${d.node_name}`);
  if (d.source && d.source !== "MANUAL") parts.push(`(${String(d.source).toLowerCase()})`);
  if (d.reason) parts.push(`· ${String(d.reason).replace(/_/g, " ")}`);
  return parts.join(" ") || (e.target_id ?? "");
}

const COLUMNS = { at: { desc: true }, actor: {}, action: {} };

/** The audit trail, newest first. It can't be changed. */
export function AuditTab({ token, onSessionEnded }: AdminTabProps) {
  const [action, setAction] = useState("");
  const { error, fail } = useErrors(onSessionEnded);

  // Paged, searched (actor's LAN ID) and filtered on the server; as you type or choose (FILTERS in tokens.css).
  const list = useServerList((p) => listAudit(token, p, { action }), COLUMNS, { key: "at", dir: "desc" }, fail, action);
  const { rows, sort, toggle, pager } = list;
  const actions = list.data?.actions ?? [];

  return (
    <section className="panel" aria-label="Audit trail">

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input
            type="search"
            value={list.query}
            onChange={(e) => list.setQuery(e.target.value)}
            placeholder="Search by LAN ID"
            aria-label="Search by LAN ID"
          />
        </label>
        <label className="filter">
          <span className="visually-hidden">Action</span>
          <Select value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">All actions</option>
            {actions.map((a) => (
              <option key={a} value={a}>
                {a}
              </option>
            ))}
          </Select>
        </label>
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading events…</p>
      ) : list.total === 0 && !list.searching && !action ? (
        <p className="admin-message">No events.</p>
      ) : list.total === 0 ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col style={{ width: "18%" }} />
              <col style={{ width: "14%" }} />
              <col style={{ width: "22%" }} />
              <col />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="When" sortKey="at" sort={sort} onSort={toggle} />
                <SortHeader label="By" sortKey="actor" sort={sort} onSort={toggle} />
                <SortHeader label="Action" sortKey="action" sort={sort} onSort={toggle} />
                <SortHeader label="Details" sort={sort} onSort={toggle} />
              </tr>
            </thead>
            <tbody>
              {rows.map((e) => (
                <tr key={e.id}>
                  <td className="muted">{when(e.at)}</td>
                  <td>{e.actor ?? <span className="muted">System</span>}</td>
                  <td>
                    <span className="code">{e.action}</span>
                  </td>
                  <td className="truncate">
                    {summary(e)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager {...pager} />
        </>
      )}
    </section>
  );
}
