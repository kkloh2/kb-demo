import { useEffect, useMemo, useState } from "react";
import { listAudit, type AuditEvent } from "../../api/access";
import { SearchIcon } from "../../components/Icons";
import { Pager, usePagination } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SortHeader, useSort } from "../../components/Sort";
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

/** The audit trail, newest first. It can't be changed. */
export function AuditTab({ token, onSessionEnded }: AdminTabProps) {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [query, setQuery] = useState("");
  const [action, setAction] = useState("");
  const { error, fail } = useErrors(onSessionEnded);

  useEffect(() => {
    listAudit(token, { limit: 500 }).then(setEvents).catch(fail);
  }, [token, fail]);

  // Filters apply as you type or choose (see FILTERS in tokens.css).
  const actions = useMemo(() => [...new Set((events ?? []).map((e) => e.action))].sort(), [events]);
  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (events ?? []).filter(
      (e) => (!q || (e.actor ?? "system").toLowerCase().includes(q)) && (!action || e.action === action),
    );
  }, [events, query, action]);

  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      at: { value: (e) => e.at, desc: true },
      actor: { value: (e) => e.actor ?? "" },
      action: { value: (e) => e.action },
    },
    { key: "at", dir: "desc" },
  );
  const { rows, ...pager } = usePagination(sorted);

  return (
    <section className="panel" aria-labelledby="audit-title">
      <div className="panel__head">
        <div>
          <h2 id="audit-title" className="panel__title">
            Audit trail
          </h2>
        </div>
      </div>

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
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
      ) : events === null ? (
        <p className="admin-message">Loading events…</p>
      ) : events.length === 0 ? (
        <p className="admin-message">No events.</p>
      ) : filtered.length === 0 ? (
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
