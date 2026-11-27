import { useEffect, useMemo, useState } from "react";
import { bytes, getRun, type ItemStatus, type KbDetail as Kb, type Run, type RunDetail } from "../../api/knowledgeBases";
import { Alert, ErrorMessage, when } from "../../components/common";
import { DownloadIcon, EditIcon, EyeIcon, FileIcon, SearchIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager, usePagination } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SortHeader, useSort } from "../../components/Sort";
import { EditSetting } from "./EditSetting";
import { ITEM_STATUSES, ItemStatusPill, RunStatusPill, TRIGGER_LABEL, itemLabel } from "./pills";
import { zoneName } from "./SyncFields";

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** The server sends UTC times, sometimes without the "Z". */
const ms = (iso: string) => Date.parse(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);

/** "1 min", "12 min", "1 h 5 min"; "—" while running. */
export function duration(r: Run): string {
  if (!r.finished_at) return "—";
  const min = Math.max(1, Math.round((ms(r.finished_at) - ms(r.started_at)) / 60000));
  return min < 60 ? `${min} min` : `${Math.floor(min / 60)} h${min % 60 ? ` ${min % 60} min` : ""}`;
}

const AVAILABLE = ["added", "modified", "unmodified"] as const;
const UNAVAILABLE = ["deleted", "failed", "skipped", "blocked"] as const;
type CountKey = (typeof AVAILABLE)[number] | (typeof UNAVAILABLE)[number];
const sum = (r: Run, keys: readonly CountKey[]) => keys.reduce((n, k) => n + r[k], 0);
export const scanned = (r: Run) => sum(r, AVAILABLE) + sum(r, UNAVAILABLE);

const runLabel = (r: Run) => `${when(r.started_at)} · ${TRIGGER_LABEL[r.trigger]}`;

// --------------------------------------------------------------------------- sync schedules

interface SchedulesProps {
  token: string;
  kb: Kb;
  manage: boolean;
  syncing: boolean;
  runs: Run[] | null;
  error: string | null;
  onReport: (runId: string) => void;
  onSaved: (kb: Kb) => void;
  onSessionEnded: (m: string) => void;
}

/** Sync schedules: when the knowledge base syncs, and every sync so far. */
export function SchedulesTab({ token, kb, manage, syncing, runs, error, onReport, onSaved, onSessionEnded }: SchedulesProps) {
  const [editing, setEditing] = useState(false);
  const daily = kb.sync_schedule === "DAILY";
  const days = [...kb.sync_days].sort();

  return (
    <>
      <section className="panel" aria-labelledby="kb-schedule-title">
        <div className="panel__head">
          <h2 id="kb-schedule-title" className="panel__title">
            Sync schedule
          </h2>
        </div>
        <table className="data-table">
          <colgroup>
            <col style={{ width: "22%" }} />
            <col style={{ width: "18%" }} />
            <col />
            <col style={{ width: "22%" }} />
            <col style={{ width: "64px" }} />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">Occurrence</th>
              <th scope="col">Time</th>
              <th scope="col">Days</th>
              <th scope="col">Next sync</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>{daily ? "Daily" : "Manual"}</td>
              <td className={daily ? undefined : "muted"}>{daily ? `${kb.sync_time} (${zoneName(kb.timezone)})` : "—"}</td>
              <td className={daily ? "truncate" : "muted"}>
                {daily ? (days.length === 7 ? "Every day" : days.map((d) => DAYS[d]).join(", ")) : "—"}
              </td>
              <td className={kb.next_sync_at ? undefined : "muted"}>{daily ? when(kb.next_sync_at) : "—"}</td>
              <td className="row-actions">
                <button type="button" className="row-btn" aria-label="Edit the sync schedule"
                  disabled={!manage || syncing} onClick={() => setEditing(true)}>
                  <EditIcon />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
        <Modal open={editing} title="Edit sync schedule" onClose={() => setEditing(false)}>
          {editing && (
            <EditSetting token={token} kb={kb} setting="sync" onCancel={() => setEditing(false)}
              onSaved={(k) => { setEditing(false); onSaved(k); }} onSessionEnded={onSessionEnded} />
          )}
        </Modal>
      </section>

      <ActivityPanel runs={runs} error={error} onReport={onReport} />
    </>
  );
}

const FRAMES = [
  { value: "1", label: "Last 24 hours" },
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last 90 days" },
  { value: "", label: "All time" },
];

function ActivityPanel({ runs, error, onReport }: { runs: Run[] | null; error: string | null; onReport: (id: string) => void }) {
  const [frame, setFrame] = useState("90");
  const [status, setStatus] = useState("");

  const filtered = useMemo(() => {
    const since = frame ? Date.now() - Number(frame) * 86400000 : 0;
    return (runs ?? []).filter((r) => ms(r.started_at) >= since && (!status || r.status === status));
  }, [runs, frame, status]);
  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      started: { value: (r) => r.started_at, desc: true },
      status: { value: (r) => r.status },
      duration: { value: (r) => (r.finished_at ? ms(r.finished_at) - ms(r.started_at) : -1), desc: true },
      scanned: { value: scanned, desc: true },
      type: { value: (r) => TRIGGER_LABEL[r.trigger] },
      by: { value: (r) => r.started_by ?? "" },
    },
    { key: "started", dir: "desc" },
  );
  const { rows, ...pager } = usePagination(sorted);

  return (
    <section className="panel" aria-labelledby="kb-activity-title">
      <div className="panel__head">
        <h2 id="kb-activity-title" className="panel__title">
          Sync activity
        </h2>
      </div>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : runs === null ? (
        <p className="admin-message">Loading sync activity…</p>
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
                <option value="SUCCEEDED">Succeeded</option>
                <option value="PARTIAL">Partly synced</option>
                <option value="FAILED">Failed</option>
              </Select>
            </label>
          </div>
          {filtered.length === 0 ? (
            <p className="admin-message">{runs.length ? "Nothing matches." : "No syncs yet."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col style={{ width: "17%" }} />
                  <col style={{ width: "13%" }} />
                  <col style={{ width: "13%" }} />
                  <col style={{ width: "17%" }} />
                  <col style={{ width: "13%" }} />
                  <col />
                  <col style={{ width: "64px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <SortHeader label="Start time" sortKey="started" sort={sort} onSort={toggle} />
                    <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                    <SortHeader label="Duration" sortKey="duration" sort={sort} onSort={toggle} />
                    <SortHeader label="Items scanned" sortKey="scanned" sort={sort} onSort={toggle} />
                    <SortHeader label="Type" sortKey="type" sort={sort} onSort={toggle} />
                    <SortHeader label="Started by" sortKey="by" sort={sort} onSort={toggle} />
                    <th scope="col">
                      <span className="visually-hidden">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.id}>
                      <td>{when(r.started_at)}</td>
                      <td>
                        <RunStatusPill status={r.status} />
                      </td>
                      <td className={r.finished_at ? undefined : "muted"}>{duration(r)}</td>
                      <td>{scanned(r)}</td>
                      <td>{TRIGGER_LABEL[r.trigger]}</td>
                      <td className="truncate">{r.started_by ?? <span className="muted">System</span>}</td>
                      <td className="row-actions">
                        <button type="button" className="row-btn" aria-label="View the sync report"
                          onClick={() => onReport(r.id)}>
                          <EyeIcon />
                        </button>
                      </td>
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

// --------------------------------------------------------------------------- sync reports

interface ReportsProps {
  token: string;
  kb: Kb;
  runs: Run[] | null;
  error: string | null;
  runId: string | null;
  onPick: (runId: string) => void;
  onSessionEnded: (m: string) => void;
}

/** Sync reports: one sync — how it went, what it found, and every item it processed. */
export function ReportsTab({ token, kb, runs, error, runId, onPick, onSessionEnded }: ReportsProps) {
  const run = runs?.find((r) => r.id === runId) ?? runs?.[0] ?? null;
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);

  // Load the items again when another sync is picked or the picked one finishes.
  useEffect(() => {
    if (!run) return;
    let live = true;
    setDetailError(null);
    getRun(token, kb.id, run.id)
      .then((d) => live && setDetail(d))
      .catch((e) => {
        if (!live) return;
        if (e?.status === 401) onSessionEnded(e.message);
        else setDetailError(e instanceof Error ? e.message : "Couldn't load the report.");
      });
    return () => {
      live = false;
    };
  }, [token, kb.id, run?.id, run?.status, onSessionEnded]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <section className="panel"><ErrorMessage>{error}</ErrorMessage></section>;
  if (runs === null) return <section className="panel"><p className="admin-message">Loading sync reports…</p></section>;
  if (!run) return <section className="panel"><p className="admin-message">No syncs yet.</p></section>;
  const items = detail?.id === run.id ? detail.items : null;

  return (
    <>
      <section className="panel" aria-labelledby="kb-overview-title">
        <div className="panel__head">
          <h2 id="kb-overview-title" className="panel__title">
            Overview
          </h2>
        </div>
        <div className="toolbar">
          <label className="filter filter--wide">
            <span className="visually-hidden">Sync</span>
            <Select value={run.id} onChange={(e) => onPick(e.target.value)}>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  {runLabel(r)}
                </option>
              ))}
            </Select>
          </label>
        </div>
        {run.error && <Alert>{run.error}</Alert>}
        <table className="data-table">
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
              <td>Sync status</td>
              <td>
                <RunStatusPill status={run.status} />
              </td>
            </tr>
            <tr>
              <td>Sync type</td>
              <td>{TRIGGER_LABEL[run.trigger]}</td>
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
              <td>Started by</td>
              <td>{run.started_by ?? <span className="muted">System</span>}</td>
            </tr>
          </tbody>
        </table>
      </section>

      <section className="panel" aria-labelledby="kb-summary-title">
        <div className="panel__head">
          <h2 id="kb-summary-title" className="panel__title">
            Items summary
          </h2>
        </div>
        <SummaryTable run={run} />
      </section>

      <ItemsPanel key={run.id} run={run} items={items} error={detailError} kbName={kb.name} />
    </>
  );
}

const SUMMARY = [...AVAILABLE, ...UNAVAILABLE].map((key) => ({
  key,
  status: key.toUpperCase() as ItemStatus,
  availability: (AVAILABLE as readonly string[]).includes(key) ? "Available" : "Unavailable",
}));

/** How many files ended in each status. Starts sorted by availability (Available first), then
 *  in sync order: Added, Modified, Unmodified; Deleted, Failed, Skipped, Blocked. */
function SummaryTable({ run }: { run: Run }) {
  const rows = useMemo(() => SUMMARY.map((r) => ({ ...r, count: run[r.key] })), [run]);
  const { sorted, sort, toggle } = useSort(
    rows,
    {
      status: { value: (r) => itemLabel(r.status) },
      availability: { value: (r) => r.availability },
      items: { value: (r) => r.count, desc: true },
    },
    { key: "availability", dir: "asc" },
  );
  return (
    <table className="data-table">
      <colgroup>
        <col style={{ width: "34%" }} />
        <col style={{ width: "34%" }} />
        <col />
      </colgroup>
      <thead>
        <tr>
          <SortHeader label="Item status" sortKey="status" sort={sort} onSort={toggle} />
          <SortHeader label="Availability" sortKey="availability" sort={sort} onSort={toggle} />
          <SortHeader label="Items" sortKey="items" sort={sort} onSort={toggle} />
        </tr>
      </thead>
      <tbody>
        {sorted.map((r) => (
          <tr key={r.key}>
            <td>
              <ItemStatusPill status={r.status} />
            </td>
            <td>{r.availability}</td>
            <td className={r.count ? undefined : "muted"}>{r.count}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

type ReportItem = RunDetail["items"][number];

function ItemsPanel({ run, items, error, kbName }: { run: Run; items: ReportItem[] | null; error: string | null; kbName: string }) {
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");

  const filtered = useMemo(() => {
    const qy = query.trim().toLowerCase();
    return (items ?? []).filter((i) => (!qy || i.path.toLowerCase().includes(qy)) && (!status || i.status === status));
  }, [items, query, status]);
  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      name: { value: (i) => i.path.slice(i.path.lastIndexOf("/") + 1) },
      path: { value: (i) => i.path.slice(0, i.path.lastIndexOf("/")) || "/" },
      status: { value: (i) => itemLabel(i.status) },
      error: { value: (i) => i.error ?? "" },
      size: { value: (i) => i.size, desc: true },
    },
    { key: "name", dir: "asc" },
  );
  const { rows, ...pager } = usePagination(sorted, 10);

  function download() {
    const cell = (v: string | number | null) => `"${String(v ?? "").replace(/"/g, '""')}"`;
    const lines = [
      ["Name", "Path", "Location", "Status", "Error message", "Size (bytes)"].map(cell).join(","),
      ...sorted.map((i) => {
        const cut = i.path.lastIndexOf("/");
        return [i.path.slice(cut + 1), i.path.slice(0, cut) || "/", i.location,
          itemLabel(i.status), i.error, i.size].map(cell).join(",");
      }),
    ];
    const url = URL.createObjectURL(new Blob([lines.join("\r\n")], { type: "text/csv" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${kbName} sync ${run.started_at.slice(0, 16).replace("T", " ").replace(":", "")}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="panel" aria-labelledby="kb-items-title">
      <div className="panel__head">
        <h2 id="kb-items-title" className="panel__title">
          Sync items{items ? ` (${items.length})` : ""}
        </h2>
        <button type="button" className="btn-primary" disabled={!sorted.length} onClick={download}>
          <DownloadIcon />
          Download report (CSV)
        </button>
      </div>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : items === null ? (
        <p className="admin-message">Loading items…</p>
      ) : (
        <>
          <div className="toolbar">
            <label className="search">
              <SearchIcon />
              <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search by name or path"
                aria-label="Search by name or path" />
            </label>
            <label className="filter">
              <span className="visually-hidden">Status</span>
              <Select value={status} onChange={(e) => setStatus(e.target.value)}>
                <option value="">All statuses</option>
                {ITEM_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {itemLabel(s)}
                  </option>
                ))}
              </Select>
            </label>
          </div>
          {filtered.length === 0 ? (
            <p className="admin-message">{items.length ? "Nothing matches." : "No items."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col style={{ width: "28%" }} />
                  <col style={{ width: "26%" }} />
                  <col style={{ width: "130px" }} />
                  <col />
                  <col style={{ width: "100px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                    <SortHeader label="Path" sortKey="path" sort={sort} onSort={toggle} />
                    <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                    <SortHeader label="Error message" sortKey="error" sort={sort} onSort={toggle} />
                    <SortHeader label="Size" sortKey="size" sort={sort} onSort={toggle} />
                  </tr>
                </thead>
                <tbody>
                  {rows.map((i) => (
                    <tr key={i.item_id}>
                      <td>
                        <ItemName path={i.path} />
                      </td>
                      <td className="truncate muted">{folderOf(i.path)}</td>
                      <td>
                        <ItemStatusPill status={i.status} />
                      </td>
                      <td className={i.error ? "truncate" : "muted"}>{i.error ?? "—"}</td>
                      <td className="muted">{bytes(i.size)}</td>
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

/** "/Policies/Credit.pdf" -> "/Policies"; top-level items -> "/". */
const folderOf = (path: string) => path.slice(0, path.lastIndexOf("/")) || "/";

function ItemName({ path }: { path: string }) {
  return (
    <div className="item-name">
      <span className="item-name__icon">
        <FileIcon />
      </span>
      <span className="truncate">{path.slice(path.lastIndexOf("/") + 1)}</span>
    </div>
  );
}
