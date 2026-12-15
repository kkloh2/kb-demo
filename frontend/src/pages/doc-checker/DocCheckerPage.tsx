import { useCallback, useRef, useState, type DragEvent } from "react";
import { ACCEPT, checkFile, isCheckable, type CheckDetail } from "../../api/docChecker";
import { ApiError } from "../../api/http";
import { Alert, success, type Message } from "../../components/common";
import { AlertIcon, FileIcon, ReportIcon, UploadIcon } from "../../components/Icons";
import { SortHeader, useSort } from "../../components/Sort";
import type { ModulePageProps } from "../../layouts/AppShell";
import { CheckSheet } from "./CheckSheet";
import { ResultPill } from "./pills";
import { docChecks, useDocChecks, type Row } from "./results";
import "../../styles/doc-checker.css";

const typeOf = (name: string) => name.slice(name.lastIndexOf(".") + 1).toLowerCase();

/** What the report side sheet reads, from a result held in the page. */
function detail(r: Row): CheckDetail {
  const res = r.result;
  return {
    id: String(r.key), file_name: r.file_name, file_type: r.file_type, size: res?.size ?? null, status: r.status === "DONE" ? "DONE" : "FAILED",
    score: res?.score ?? null, grade: res?.grade ?? null, units: res?.units ?? null, unit_name: res?.unit_name ?? null,
    error: res?.error ?? r.error, created_at: new Date().toISOString(), finished_at: new Date().toISOString(),
    report: res?.report ?? null, has_markdown: !!res?.markdown,
  };
}

/**
 * Document checker: drop or choose PDF and PowerPoint files on the page and see how AI-friendly they
 * are. Each file is checked straight away, one after another; the results show below the drop zone
 * until you sign out or reload (results.ts), and nothing is stored.
 */
export function DocCheckerPage({ token, onSessionEnded }: ModulePageProps) {
  const { rows, checking } = useDocChecks(); // kept while you're signed in (results.ts)
  const [over, setOver] = useState(false);
  const [wrong, setWrong] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const [open, setOpen] = useState<Row | null>(null);

  const { sorted, sort, toggle } = useSort(rows, {
    name: { value: (r) => r.file_name },
    type: { value: (r) => r.file_type },
    score: { value: (r) => r.result?.score ?? null, desc: true },
    grade: { value: (r) => r.result?.grade ?? null },
  }, { key: "name", dir: "asc" });

  function pick(list: FileList | null) {
    const all = Array.from(list ?? []);
    if (input.current) input.current.value = "";
    if (!all.length || checking) return;
    const bad = all.filter((f) => !isCheckable(f.name));
    setWrong(bad.length
      ? `${bad.map((f) => f.name).join(", ")}: only PDF and PowerPoint files (.pdf, .pptx, .pptm) can be checked.`
      : null);
    const ok = all.filter((f) => isCheckable(f.name));
    if (ok.length) void checkAll(ok);
  }

  function drop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setOver(false);
    pick(e.dataTransfer.files);
  }

  // Runs on even if you move to another page; signing out stops it.
  async function checkAll(files: File[]) {
    const gen = docChecks.generation();
    docChecks.setChecking(true);
    const added = docChecks.add(files.map((f) => ({
      file_name: f.name, file_type: typeOf(f.name), status: "RUNNING" as const, result: null, error: null,
    })));
    setNotice(null);
    for (const [i, f] of files.entries()) { // one at a time: each check runs on the server there and then
      if (docChecks.generation() !== gen) return;
      try {
        const result = await checkFile(token, f);
        if (docChecks.generation() !== gen) return;
        docChecks.update(added[i].key, { status: result.status, result, file_name: result.file_name, file_type: result.file_type });
      } catch (e) {
        if (docChecks.generation() !== gen) return;
        if (e instanceof ApiError && e.status === 401) {
          docChecks.setChecking(false);
          onSessionEnded(e.message);
          return;
        }
        docChecks.update(added[i].key, { status: "FAILED", error: e instanceof Error ? e.message : "Couldn't check this file." });
      }
    }
    docChecks.setChecking(false);
    setNotice(success(`Checked ${files.length} ${files.length === 1 ? "file" : "files"}.`));
  }

  const close = useCallback(() => setOpen(null), []);
  const current = open ? rows.find((r) => r.key === open.key) ?? null : null;

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Document Checker</h1>
      </div>

      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className={`drop-zone drop-zone--page${over ? " drop-zone--over" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setOver(!checking); }} onDragLeave={() => setOver(false)} onDrop={drop}>
          <span className="drop-zone__icon" aria-hidden="true"><UploadIcon /></span>
          <span>{checking ? "Checking…" : "Drop PDF or PowerPoint files here"}</span>
          <span className="upload-picks">
            <button type="button" className="btn-secondary" disabled={checking} onClick={() => input.current?.click()}>
              <UploadIcon />
              Choose files
            </button>
          </span>
        </div>
        <input ref={input} type="file" hidden multiple accept={ACCEPT} aria-label="Files to check"
          onChange={(e) => pick(e.target.files)} />
        {wrong && (
          <span className="field-error" role="alert">
            <AlertIcon />
            {wrong}
          </span>
        )}

      {rows.length > 0 && (
        <section className="panel" aria-label="Checks">
          <table className="data-table">
            <colgroup>
              <col />
              <col style={{ width: "110px" }} />
              <col style={{ width: "110px" }} />
              <col style={{ width: "160px" }} />
              <col style={{ width: "64px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="File" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Type" sortKey="type" sort={sort} onSort={toggle} />
                <SortHeader label="Score" sortKey="score" sort={sort} onSort={toggle} />
                <SortHeader label="Grade" sortKey="grade" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {sorted.map((r) => (
                <tr key={r.key} className={current?.key === r.key ? "row--selected" : undefined}>
                  <td>
                    <div className="item-name">
                      <span className="item-name__icon">
                        <FileIcon />
                      </span>
                      <span className="truncate">{r.file_name}</span>
                    </div>
                  </td>
                  <td>{r.file_type.toUpperCase()}</td>
                  <td className={r.result?.score == null ? "muted" : undefined}>{r.result?.score ?? "—"}</td>
                  <td>
                    <ResultPill check={{ status: r.status, grade: r.result?.grade ?? null }} />
                  </td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Open the report for ${r.file_name}`}
                      disabled={r.status === "RUNNING"} onClick={() => setOpen(r)}>
                      <ReportIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      {current && current.status !== "RUNNING" && (
        <CheckSheet key={current.key} title={current.file_name} version={current.status}
          load={() => Promise.resolve(detail(current))}
          loadMarkdown={() => Promise.resolve(new Blob([current.result?.markdown ?? ""], { type: "text/markdown" }))}
          onClose={close} onSessionEnded={onSessionEnded} />
      )}
    </div>
  );
}
