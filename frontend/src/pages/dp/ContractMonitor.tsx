import { useEffect, useMemo, useState } from "react";
import {
  getQualityContract, getQualityRun, latestQualityRuns, listContractProducts, listQualityRuns, qualityRunCsv,
  type QualityContract, type QualityResult, type QualityRun,
} from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { Alert, ErrorMessage, useErrors, when } from "../../components/common";
import { ChevronIcon, DownloadIcon, ReportIcon, SearchIcon } from "../../components/Icons";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { Select } from "../../components/Select";
import { SortHeader, useSort } from "../../components/Sort";
import { timeAgo } from "../../lib/time";

// --------------------------------------------------------------------------- statuses

type Tone = "ok" | "info" | "bad" | "muted";
type Status = QualityRun["status"] | QualityResult["status"] | "NONE";

const STATUS: Record<Status, [string, Tone]> = {
  RUNNING: ["Running", "info"],
  PASSED: ["Passed", "ok"],
  FAILED: ["Failed", "bad"],
  NONE: ["Not checked", "muted"],
};

/** A run's or a check's status; NONE: a data contract never checked. */
export const QualityStatusPill = ({ status }: { status: Status }) => (
  <span className={`pill pill--${STATUS[status][1]}`}>{STATUS[status][0]}</span>
);

/** "75%", "66.7%"; "—" with no run or no checks. */
export const passRate = (r: QualityRun | null | undefined) => (r?.pass_rate == null ? "—" : `${r.pass_rate}%`);

/** The server sends UTC times, sometimes without the "Z". */
const ms = (iso: string) => Date.parse(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);

/** "45 s", "3 min", "1 h 5 min"; "—" while running. */
function duration(r: QualityRun): string {
  if (!r.finished_at) return "—";
  const s = Math.max(0, Math.round((ms(r.finished_at) - ms(r.started_at)) / 1000));
  if (s < 60) return `${s} s`;
  const min = Math.round(s / 60);
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ""}`;
}

// --------------------------------------------------------------------------- the page

type Tab = "activity" | "reports" | "products";

/** One data contract in Product Monitoring: its quality check runs (Check activity) and each run's report
 *  (Check reports), as a knowledge base shows its syncs; and the data products that use it. */
export function ContractMonitor({ token, contract: first, onBack, onGone, onOpenProduct, onSessionEnded }: {
  token: string;
  contract: QualityContract;
  onBack: () => void;
  onGone: () => void;
  onOpenProduct: (dpId: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [contract, setContract] = useState(first);
  const [tab, setTab] = useState<Tab>("activity");
  const [runs, setRuns] = useState<QualityRun[] | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  useEffect(() => {
    getQualityContract(token, first.id)
      .then(setContract)
      .catch((err) => (err instanceof ApiError && (err.status === 404 || err.status === 403) ? onGone() : fail(err)));
    latestQualityRuns(token, first.id).then(setRuns).catch(fail);
  }, [token, first.id, onGone, fail]);

  const last = contract.last_run;
  const tabs: { key: Tab; label: string }[] = [
    { key: "activity", label: "Check activity" },
    { key: "reports", label: "Check reports" },
    { key: "products", label: "Data products" },
  ];

  return (
    <div className="page">
      <button type="button" className="back-link" onClick={onBack}>
        <ChevronIcon dir="left" />
        All data contracts
      </button>

      <header className="detail-head">
        <div className="page-head">
          <span className="detail-head__icon" aria-hidden="true">
            <ReportIcon />
          </span>
          <h1 className="page__title">{contract.name}</h1>
        </div>
        <p className="detail-head__meta">
          <QualityStatusPill status={last?.status ?? "NONE"} />
          <span>{last ? `Last checked ${timeAgo(last.started_at)}` : "Never checked"}</span>
          <span aria-hidden="true">·</span>
          <span>{contract.version ? `Version ${contract.version}` : "No version"}</span>
        </p>
      </header>

      <div className="tabs" role="tablist" aria-label="Data contract">
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" id={`qc-tab-${t.key}`} aria-selected={tab === t.key}
            aria-controls={`qc-panel-${t.key}`} className="tab" onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`qc-panel-${tab}`} aria-labelledby={`qc-tab-${tab}`}>
        {tab === "activity" && (
          <ActivityPanel token={token} contract={contract} onReport={(id) => { setRunId(id); setTab("reports"); }}
            onSessionEnded={onSessionEnded} />
        )}
        {tab === "reports" && (
          <ReportsTab token={token} contract={contract} runs={runs} error={error} runId={runId} onPick={setRunId}
            onSessionEnded={onSessionEnded} />
        )}
        {tab === "products" && (
          <ProductsTab token={token} contract={contract} onOpen={onOpenProduct} onSessionEnded={onSessionEnded} />
        )}
      </div>
    </div>
  );
}

// --------------------------------------------------------------------------- data products

const PRODUCT_COLUMNS = { name: {}, port: {}, kind: {} };
const PORT_KIND = { INPUT: "Input", OUTPUT: "Output" } as const;

/** The data products (that the person sees) with a port that uses the data contract, one row per port;
 *  a row opens the data product. */
function ProductsTab({ token, contract, onOpen, onSessionEnded }: {
  token: string;
  contract: QualityContract;
  onOpen: (dpId: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => listContractProducts(token, contract.id, p), PRODUCT_COLUMNS, { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;

  return (
    <section className="panel" aria-label="Data products">
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading data products…</p>
      ) : (
        <>
          <div className="toolbar">
            <label className="search">
              <SearchIcon />
              <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
                placeholder="Search data products" aria-label="Search data products" />
            </label>
          </div>
          {list.total === 0 ? (
            <p className="admin-message">{list.searching ? "Nothing matches." : "No data products use it."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col />
                  <col style={{ width: "30%" }} />
                  <col style={{ width: "140px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                    <SortHeader label="Port" sortKey="port" sort={sort} onSort={toggle} />
                    <SortHeader label="Port type" sortKey="kind" sort={sort} onSort={toggle} />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((d) => (
                    <tr key={`${d.id}:${d.kind}:${d.port_name}`} className="row--link" tabIndex={0} aria-label={`Open ${d.name}`}
                      onClick={() => onOpen(d.id)}
                      onKeyDown={(e) => e.target === e.currentTarget && e.key === "Enter" && onOpen(d.id)}>
                      <td className="truncate">{d.name}</td>
                      <td className="truncate">{d.port_name}</td>
                      <td>{PORT_KIND[d.kind]}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Pager {...pager} />
            </>
          )}
        </>
      )}
    </section>
  );
}

// --------------------------------------------------------------------------- check activity

const FRAMES = [
  { value: "1", label: "Last 24 hours" },
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last 90 days" },
  { value: "", label: "All time" },
];

const RUN_COLUMNS = {
  started: { desc: true }, status: {}, total: { desc: true }, passed: { desc: true },
  failed: { desc: true }, rate: { desc: true },
};

/** Every quality check run of the data contract: paged, filtered (time frame, status) and sorted on the server. */
function ActivityPanel({ token, contract, onReport, onSessionEnded }: {
  token: string;
  contract: QualityContract;
  onReport: (id: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [frame, setFrame] = useState("90");
  const [status, setStatus] = useState("");
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => listQualityRuns(token, contract.id, p, { status, days: frame }),
    RUN_COLUMNS, { key: "started", dir: "desc" }, fail, { frame, status, last: contract.last_run?.id ?? null });
  const { rows, sort, toggle, pager } = list;

  return (
    <section className="panel" aria-label="Check activity">
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading check activity…</p>
      ) : (
        <>
          <div className="toolbar">
            <label className="filter">
              <span className="visually-hidden">Time frame</span>
              <Select value={frame} onChange={(e) => setFrame(e.target.value)}>
                {FRAMES.map((f) => (
                  <option key={f.value} value={f.value}>
                    {f.label}
                  </option>
                ))}
              </Select>
            </label>
            <label className="filter">
              <span className="visually-hidden">Status</span>
              <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">All statuses</option>
                <option value="RUNNING">Running</option>
                <option value="PASSED">Passed</option>
                <option value="FAILED">Failed</option>
              </Select>
            </label>
          </div>
          {list.total === 0 ? (
            <p className="admin-message">{status || frame ? "Nothing matches." : "No check runs yet."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col />
                  <col style={{ width: "112px" }} />
                  <col style={{ width: "116px" }} />
                  <col style={{ width: "116px" }} />
                  <col style={{ width: "108px" }} />
                  <col style={{ width: "164px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <SortHeader label="Start time" sortKey="started" sort={sort} onSort={toggle} />
                    <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                    <SortHeader label="Checks" sortKey="total" sort={sort} onSort={toggle} />
                    <SortHeader label="Passed" sortKey="passed" sort={sort} onSort={toggle} />
                    <SortHeader label="Failed" sortKey="failed" sort={sort} onSort={toggle} />
                    <SortHeader label="Quality score" sortKey="rate" sort={sort} onSort={toggle} />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id} className="row--link" tabIndex={0} aria-label={`View the check report of ${when(r.started_at)}`}
                      onClick={() => onReport(r.id)}
                      onKeyDown={(e) => e.target === e.currentTarget && e.key === "Enter" && onReport(r.id)}>
                      <td>{when(r.started_at)}</td>
                      <td>
                        <QualityStatusPill status={r.status} />
                      </td>
                      <td>{r.total}</td>
                      <td className={r.passed ? undefined : "muted"}>{r.passed}</td>
                      <td className={r.failed ? undefined : "muted"}>{r.failed}</td>
                      <td className={r.pass_rate == null ? "muted" : undefined}>{passRate(r)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Pager {...pager} />
            </>
          )}
        </>
      )}
    </section>
  );
}

// --------------------------------------------------------------------------- check reports

/** One run: how it went (with the error message naming the checks that failed), how many checks passed and
 *  failed, and every check. */
function ReportsTab({ token, contract, runs, error, runId, onPick, onSessionEnded }: {
  token: string;
  contract: QualityContract;
  runs: QualityRun[] | null;
  error: string | null;
  runId: string | null;
  onPick: (id: string) => void;
  onSessionEnded: (m: string) => void;
}) {
  const run = runs?.find((r) => r.id === runId) ?? runs?.[0] ?? null;
  if (error) return <section className="panel"><ErrorMessage>{error}</ErrorMessage></section>;
  if (runs === null) return <section className="panel"><p className="admin-message">Loading check reports…</p></section>;
  if (!run) return <section className="panel"><p className="admin-message">No check runs yet.</p></section>;

  return (
    <>
      <section className="panel" aria-labelledby="qc-overview-title">
        <div className="panel__head">
          <h2 id="qc-overview-title" className="panel__title">
            Overview
          </h2>
        </div>
        <div className="toolbar">
          <label className="filter filter--wide">
            <span className="visually-hidden">Check run</span>
            <Select value={run.id} onChange={(e) => onPick(e.target.value)}>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {when(r.started_at)}
                </option>
              ))}
            </Select>
          </label>
        </div>
        {run.error && <Alert>{run.error}</Alert>}
        <table className="data-table data-table--fields">
          <colgroup>
            <col style={{ width: "34%" }} />
            <col />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Value</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Check status</td>
              <td>
                <QualityStatusPill status={run.status} />
              </td>
            </tr>
            <tr>
              <td>Duration</td>
              <td className={run.finished_at ? undefined : "muted"}>{duration(run)}</td>
            </tr>
            <tr>
              <td>Start time</td>
              <td>{when(run.started_at)}</td>
            </tr>
            <tr>
              <td>End time</td>
              <td className={run.finished_at ? undefined : "muted"}>{when(run.finished_at)}</td>
            </tr>
            <tr>
              <td>Total checks</td>
              <td>{run.total}</td>
            </tr>
            <tr>
              <td>Quality score</td>
              <td className={run.pass_rate == null ? "muted" : undefined}>{passRate(run)}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="panel" aria-labelledby="qc-summary-title">
        <div className="panel__head">
          <h2 id="qc-summary-title" className="panel__title">
            Checks summary
          </h2>
        </div>
        <SummaryTable run={run} />
      </section>

      <ChecksPanel key={run.id} token={token} contract={contract} run={run} onSessionEnded={onSessionEnded} />
    </>
  );
}

/** How many checks passed and failed. */
function SummaryTable({ run }: { run: QualityRun }) {
  const rows = useMemo(() => [
    { status: "PASSED" as const, count: run.passed },
    { status: "FAILED" as const, count: run.failed },
  ], [run]);
  const { sorted, sort, toggle } = useSort(
    rows,
    { status: { value: (r) => STATUS[r.status][0] }, checks: { value: (r) => r.count, desc: true } },
    { key: "status", dir: "desc" },
  );
  return (
    <table className="data-table">
      <colgroup>
        <col style={{ width: "34%" }} />
        <col />
      </colgroup>
      <thead>
        <tr>
          <SortHeader label="Check status" sortKey="status" sort={sort} onSort={toggle} />
          <SortHeader label="Checks" sortKey="checks" sort={sort} onSort={toggle} />
        </tr>
      </thead>
      <tbody>
        {sorted.map((r) => (
          <tr key={r.status}>
            <td>
              <QualityStatusPill status={r.status} />
            </td>
            <td className={r.count ? undefined : "muted"}>{r.count}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const CHECK_COLUMNS = { name: {}, table: {}, column: {}, status: {}, error: {} };

/** One run's checks: paged, searched and filtered on the server; the download is the whole matching report,
 *  as CSV, in the same order. */
function ChecksPanel({ token, contract, run, onSessionEnded }: {
  token: string;
  contract: QualityContract;
  run: QualityRun;
  onSessionEnded: (m: string) => void;
}) {
  const [status, setStatus] = useState("");
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => getQualityRun(token, contract.id, run.id, p, status), CHECK_COLUMNS,
    { key: "table", dir: "asc" }, fail, { status, runStatus: run.status }, 10);
  const { rows, sort, toggle, pager } = list;

  function download() {
    const p = { page: 1, page_size: 10, q: list.query, sort: sort.key, dir: sort.dir };
    qualityRunCsv(token, contract.id, run.id, p, status)
      .then((blob) => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `${contract.name} quality check ${run.started_at.slice(0, 16).replace("T", " ").replace(":", "")}.csv`;
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      })
      .catch(fail);
  }

  return (
    <section className="panel" aria-labelledby="qc-checks-title">
      <div className="panel__head">
        <h2 id="qc-checks-title" className="panel__title">
          Checks{list.data ? ` (${list.total})` : ""}
        </h2>
        <button type="button" className="btn-primary" disabled={!list.total} onClick={download}>
          <DownloadIcon />
          Download report (CSV)
        </button>
      </div>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading checks…</p>
      ) : (
        <>
          <div className="toolbar">
            <label className="search">
              <SearchIcon />
              <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder="Search checks"
                aria-label="Search checks" />
            </label>
            <label className="filter">
              <span className="visually-hidden">Status</span>
              <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">All statuses</option>
                <option value="PASSED">Passed</option>
                <option value="FAILED">Failed</option>
              </Select>
            </label>
          </div>
          {list.total === 0 ? (
            <p className="admin-message">{list.searching || status ? "Nothing matches." : "No checks."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col style={{ width: "21%" }} />
                  <col style={{ width: "22%" }} />
                  <col style={{ width: "125px" }} />
                  <col style={{ width: "112px" }} />
                  <col />
                </colgroup>
                <thead>
                  <tr>
                    <SortHeader label="Check" sortKey="name" sort={sort} onSort={toggle} />
                    <SortHeader label="Table" sortKey="table" sort={sort} onSort={toggle} />
                    <SortHeader label="Column" sortKey="column" sort={sort} onSort={toggle} />
                    <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                    <SortHeader label="Error message" sortKey="error" sort={sort} onSort={toggle} />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((c) => (
                    <tr key={c.rule_id}>
                      <td className="truncate">{c.name}</td>
                      <td className="truncate">{c.table}</td>
                      <td className={c.column ? "truncate" : "muted"}>{c.column ?? "—"}</td>
                      <td>
                        <QualityStatusPill status={c.status} />
                      </td>
                      <td className={c.error ? undefined : "muted"}>{c.error ?? "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <Pager {...pager} />
            </>
          )}
        </>
      )}
    </section>
  );
}
