import { useCallback, useState } from "react";
import { listQualityContracts, type QualityContract } from "../../api/dataProducts";
import { Alert, ErrorMessage, useErrors, warn, when, type Message } from "../../components/common";
import { SearchIcon } from "../../components/Icons";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";
import type { ModulePageProps } from "../../layouts/AppShell";
import "../../styles/kb.css";
import { ContractMonitor, passRate } from "./ContractMonitor";

const COLUMNS = { name: {}, version: {}, last: { desc: true }, rate: { desc: true } };

/** Product Monitoring (Data Product Factory): the data contracts used by the data products the person can see,
 *  each with its last quality check run and how many of its checks passed. A row opens the data contract's
 *  quality check reports (ContractMonitor). */
export function MonitoringPage({ token, onSessionEnded, onOpenItem }: ModulePageProps) {
  const [open, setOpen] = useState<QualityContract | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => listQualityContracts(token, p), COLUMNS, { key: "name", dir: "asc" }, fail,
    { open: open?.id ?? null });
  const { rows, sort, toggle, pager } = list;
  const data = list.data;
  const back = useCallback(() => setOpen(null), []);
  const gone = useCallback(() => {
    setOpen(null);
    setNotice(warn("That data contract no longer exists, or isn't shared with you."));
  }, []);

  if (open)
    return <ContractMonitor key={open.id} token={token} contract={open} onBack={back} onGone={gone}
      onOpenProduct={(id) => onOpenItem("DATA_PRODUCTS", id)} onSessionEnded={onSessionEnded} />;

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Product Monitoring</h1>
      </div>
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <section className="panel" aria-label="Data contracts">
        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
              placeholder="Search data contracts" aria-label="Search data contracts" />
          </label>
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : data === null ? (
          <p className="admin-message">Loading data contracts…</p>
        ) : list.total === 0 ? (
          <p className="admin-message">{list.searching ? "Nothing matches." : "No data contracts yet."}</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "120px" }} />
                <col style={{ width: "180px" }} />
                <col style={{ width: "172px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Data contract" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Version" sortKey="version" sort={sort} onSort={toggle} />
                  <SortHeader label="Last check run" sortKey="last" sort={sort} onSort={toggle} />
                  <SortHeader label="Quality score" sortKey="rate" sort={sort} onSort={toggle} />
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.id} className="row--link" tabIndex={0} aria-label={`Open ${c.name}`}
                    onClick={() => { setNotice(null); setOpen(c); }}
                    onKeyDown={(e) => e.target === e.currentTarget && e.key === "Enter" && setOpen(c)}>
                    <td className="truncate">{c.name}</td>
                    <td className={c.version ? "truncate" : "muted"}>{c.version || "—"}</td>
                    <td className={c.last_run ? undefined : "muted"}>{c.last_run ? when(c.last_run.started_at) : "—"}</td>
                    <td className={c.last_run?.pass_rate == null ? "muted" : undefined}>{passRate(c.last_run)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </section>
    </div>
  );
}
