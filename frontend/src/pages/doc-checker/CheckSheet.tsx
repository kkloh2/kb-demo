import { useEffect, useMemo, useState } from "react";
import { isWaiting, type CheckDetail, type ReportUnit } from "../../api/docChecker";
import { ApiError } from "../../api/http";
import { Alert, when } from "../../components/common";
import { DownloadIcon, ReportIcon } from "../../components/Icons";
import { Select } from "../../components/Select";
import { SideSheet } from "../../components/SideSheet";
import { SortHeader, useSort } from "../../components/Sort";
import { ResultPill, ScoreBar, UNIT_STATUSES, UnitPill, unitLabel } from "./pills";
import "../../styles/doc-checker.css";

/**
 * A check's report in the side sheet (see PAGES rule 6): used by the Document checker page, a
 * knowledge base's Synced content, a space's documents and the Approvals list. `version` changes when the check does (e.g. it finished), so
 * the report is fetched again; the stored result is shown, nothing is checked again.
 */
export function CheckSheet({ title, version, load, loadMarkdown, onClose, onSessionEnded }: {
  title: string;
  version: string;
  load: () => Promise<CheckDetail>;
  loadMarkdown: () => Promise<Blob>;
  onClose: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const [check, setCheck] = useState<CheckDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    load()
      .then((c) => live && (setCheck(c), setError(null)))
      .catch((e) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
        else setError(e instanceof Error ? e.message : "Couldn't load the report.");
      });
    return () => {
      live = false;
    };
    // `load` is a new function each render: `version` says when to fetch again.
  }, [version, onSessionEnded]);

  async function download() {
    try {
      const blob = await loadMarkdown();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${title.replace(/\.[^.]+$/, "") || "document"}.md`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
      else setError(e instanceof Error ? e.message : "Couldn't download the extracted text.");
    }
  }

  return (
    <SideSheet title={title} icon={<ReportIcon />} onClose={onClose}
      actions={
        <button type="button" className="icon-btn" aria-label="Download the extracted text (Markdown)"
          disabled={!check?.has_markdown} onClick={download}>
          <DownloadIcon />
        </button>
      }>
      {error ? (
        <div className="side-sheet__message">
          <Alert>{error}</Alert>
        </div>
      ) : !check ? (
        <p className="admin-message">Loading…</p>
      ) : isWaiting(check) ? (
        <p className="admin-message">Checking this file…</p>
      ) : check.status === "FAILED" || !check.report ? (
        <div className="side-sheet__message">
          <Alert>{check.error ?? "This file couldn't be checked."}</Alert>
        </div>
      ) : (
        <CheckReport check={check} />
      )}
    </SideSheet>
  );
}

type Tab = "summary" | "units" | "fixes";

/** The report itself: also shown inline in an approval's Review pop-up. */
export function CheckReport({ check }: { check: CheckDetail }) {
  const report = check.report!;
  const [tab, setTab] = useState<Tab>("summary");
  const unitWord = report.unit_name === "slides" ? "Slides" : "Pages";
  const fixes = useMemo(() => {
    // Highest impact first, as the checker ranks them: the checks losing the most weighted points.
    const ranked = [...report.checks].sort((a, b) => (a.score - 100) * a.weight - (b.score - 100) * b.weight);
    return [...new Set(ranked.flatMap((c) => c.recommendations))];
  }, [report]);
  const caps = report.caps.filter((c) => report.score <= c.max_score);
  const tabs: { key: Tab; label: string }[] = [
    { key: "summary", label: "Summary" },
    { key: "units", label: unitWord },
    { key: "fixes", label: `Top fixes (${fixes.length})` },
  ];

  return (
    <div className="check-report">
      {caps.map((c) => (
        <Alert key={c.reason} tone="warn">{`Score capped at ${c.max_score}: ${c.reason}`}</Alert>
      ))}
      {report.error && <Alert tone="warn">{report.error}</Alert>}

      <div className="tabs" role="tablist" aria-label="Report">
        {tabs.map((t) => (
          <button key={t.key} type="button" role="tab" id={`check-tab-${t.key}`} aria-selected={tab === t.key}
            aria-controls={`check-panel-${t.key}`} className="tab" onClick={() => setTab(t.key)}>
            {t.label}
          </button>
        ))}
      </div>

      <div role="tabpanel" id={`check-panel-${tab}`} aria-labelledby={`check-tab-${tab}`}>
        {tab === "summary" && (
          <>
            <table className="data-table data-table--wrap">
              <colgroup>
                <col style={{ width: "160px" }} />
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
                  <td>Score</td>
                  <td>{`${report.score} / 100`}</td>
                </tr>
                <tr>
                  <td>Grade</td>
                  <td>
                    <ResultPill check={check} />
                  </td>
                </tr>
                <tr>
                  <td>Verdict</td>
                  <td>{report.verdict}</td>
                </tr>
                <tr>
                  <td>{unitWord}</td>
                  <td>{report.units}</td>
                </tr>
                <tr>
                  <td>Checked</td>
                  <td>{when(check.finished_at)}</td>
                </tr>
              </tbody>
            </table>
            <table className="data-table data-table--wrap">
              <colgroup>
                <col style={{ width: "200px" }} />
                <col style={{ width: "140px" }} />
                <col />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">Check</th>
                  <th scope="col">Score</th>
                  <th scope="col">Findings</th>
                </tr>
              </thead>
              <tbody>
                {report.checks.map((c) => (
                  <tr key={c.key}>
                    <td>{c.name}</td>
                    <td>
                      <ScoreBar score={c.score} />
                    </td>
                    <td>
                      <ul>
                        {c.findings.map((f) => (
                          <li key={f}>{f}</li>
                        ))}
                      </ul>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
        {tab === "units" && <Units units={report.units_detail} word={unitWord} />}
        {tab === "fixes" &&
          (fixes.length === 0 ? (
            <p className="admin-message">Nothing to fix.</p>
          ) : (
            <table className="data-table data-table--wrap">
              <colgroup>
                <col style={{ width: "56px" }} />
                <col />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">#</th>
                  <th scope="col">Fix</th>
                </tr>
              </thead>
              <tbody>
                {fixes.map((f, i) => (
                  <tr key={f}>
                    <td>{i + 1}</td>
                    <td>{f}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ))}
      </div>
    </div>
  );
}

/** Page by page (or slide by slide): its status, score and what to fix. */
function Units({ units, word }: { units: ReportUnit[]; word: string }) {
  const [status, setStatus] = useState("");
  const filtered = useMemo(() => units.filter((u) => !status || u.status === status), [units, status]);
  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      n: { value: (u) => u.n },
      status: { value: (u) => UNIT_STATUSES.indexOf(u.status) },
      score: { value: (u) => u.score },
    },
    { key: "n", dir: "asc" },
  );
  const single = word.slice(0, -1);

  return (
    <>
      <div className="toolbar">
        <label className="filter">
          <span className="visually-hidden">Status</span>
          <Select value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">All statuses</option>
            {UNIT_STATUSES.map((s) => (
              <option key={s} value={s}>
                {unitLabel(s)}
              </option>
            ))}
          </Select>
        </label>
      </div>
      {sorted.length === 0 ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <table className="data-table data-table--wrap">
          <colgroup>
            <col style={{ width: "110px" }} />
            <col style={{ width: "110px" }} />
            <col style={{ width: "110px" }} />
            <col />
          </colgroup>
          <thead>
            <tr>
              <SortHeader label={single} sortKey="n" sort={sort} onSort={toggle} />
              <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
              <SortHeader label="Score" sortKey="score" sort={sort} onSort={toggle} />
              <SortHeader label="Notes" sort={sort} onSort={toggle} />
            </tr>
          </thead>
          <tbody>
            {sorted.map((u) => (
              <tr key={u.n}>
                <td>{u.n}</td>
                <td>
                  <UnitPill status={u.status} />
                </td>
                <td className={u.score === null ? "muted" : undefined}>{u.score ?? "—"}</td>
                <td>
                  <ul>
                    {u.notes.map((n) => (
                      <li key={n}>{n}</li>
                    ))}
                  </ul>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
