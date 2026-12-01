import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  ACCEPT,
  checkMarkdown,
  getCheck,
  isCheckable,
  isWaiting,
  listChecks,
  uploadChecks,
  type Check,
} from "../../api/docChecker";
import { Alert, ErrorMessage, info, success, useErrors, when, type Message } from "../../components/common";
import { FileDrop } from "../../components/FileDrop";
import { FileIcon, SearchIcon, UploadIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager, usePagination } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SortHeader, useSort } from "../../components/Sort";
import type { ModulePageProps } from "../../layouts/AppShell";
import { CheckSheet } from "./CheckSheet";
import { ResultPill, resultLabel } from "./pills";
import "../../styles/doc-checker.css";

const POLL_MS = 3000;
const TYPES = ["pdf", "pptx", "pptm"];
const RESULTS = ["Grade A", "Grade B", "Grade C", "Grade D", "Grade F", "Checking", "Couldn't check"];

/** Document checker: upload PDF and PowerPoint files and see how AI-friendly they are. */
export function DocCheckerPage({ token, onSessionEnded }: ModulePageProps) {
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [query, setQuery] = useState("");
  const [type, setType] = useState("");
  const [result, setResult] = useState("");
  const [adding, setAdding] = useState(false);
  const [notice, setNotice] = useState<Message | null>(null);
  const [batch, setBatch] = useState<string[]>([]); // the last upload, to say when it's all checked
  const [open, setOpen] = useState<Check | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  const load = useCallback(() => listChecks(token).then(setChecks).catch(fail), [token, fail]);
  useEffect(() => {
    void load();
  }, [load]);

  // While anything is still being checked, look again every few seconds.
  const waiting = !!checks?.some(isWaiting);
  useEffect(() => {
    if (!waiting) return;
    const id = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(id);
  }, [waiting, load]);

  useEffect(() => {
    if (!batch.length || !checks) return;
    const mine = checks.filter((c) => batch.includes(c.id));
    if (mine.length && !mine.some(isWaiting)) {
      setNotice(success(`Checked ${mine.length} ${mine.length === 1 ? "file" : "files"}.`));
      setBatch([]);
    }
  }, [checks, batch]);

  const filtered = useMemo(() => {
    const qy = query.trim().toLowerCase();
    return (checks ?? []).filter(
      (c) => (!qy || c.file_name.toLowerCase().includes(qy)) && (!type || c.file_type === type) &&
        (!result || resultLabel(c)[0] === result),
    );
  }, [checks, query, type, result]);
  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      name: { value: (c) => c.file_name },
      type: { value: (c) => c.file_type },
      score: { value: (c) => c.score, desc: true },
      grade: { value: (c) => resultLabel(c)[0] },
      checked: { value: (c) => c.finished_at ?? c.created_at, desc: true },
    },
    { key: "checked", dir: "desc" },
  );
  const { rows, ...pager } = usePagination(sorted);
  const current = open ? (checks ?? []).find((c) => c.id === open.id) ?? open : null;
  const close = useCallback(() => setOpen(null), []);

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Document checker</h1>
      </div>

      <section className="panel" aria-labelledby="checks-title">
        <div className="panel__head">
          <h2 id="checks-title" className="panel__title">
            Checks{checks ? ` (${checks.length})` : ""}
          </h2>
          <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
            <UploadIcon />
            Check files
          </button>
        </div>

        <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search files"
              aria-label="Search files" />
          </label>
          <label className="filter">
            <span className="visually-hidden">Grade</span>
            <Select value={result} onChange={(e) => setResult(e.target.value)}>
              <option value="">All grades</option>
              {RESULTS.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </Select>
          </label>
          <label className="filter">
            <span className="visually-hidden">Type</span>
            <Select value={type} onChange={(e) => setType(e.target.value)}>
              <option value="">All types</option>
              {TYPES.map((t) => (
                <option key={t} value={t}>
                  {t.toUpperCase()}
                </option>
              ))}
            </Select>
          </label>
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : checks === null ? (
          <p className="admin-message">Loading checks…</p>
        ) : checks.length === 0 ? (
          <p className="admin-message">No checks yet.</p>
        ) : filtered.length === 0 ? (
          <p className="admin-message">Nothing matches.</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "110px" }} />
                <col style={{ width: "110px" }} />
                <col style={{ width: "160px" }} />
                <col style={{ width: "200px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="File" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="Type" sortKey="type" sort={sort} onSort={toggle} />
                  <SortHeader label="Score" sortKey="score" sort={sort} onSort={toggle} />
                  <SortHeader label="Grade" sortKey="grade" sort={sort} onSort={toggle} />
                  <SortHeader label="Checked" sortKey="checked" sort={sort} onSort={toggle} />
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.id} tabIndex={0} aria-label={`Open the report for ${c.file_name}`}
                    className={`row--link${current?.id === c.id ? " row--selected" : ""}`}
                    onClick={() => setOpen(c)} onKeyDown={(e) => e.key === "Enter" && setOpen(c)}>
                    <td>
                      <div className="item-name">
                        <span className="item-name__icon">
                          <FileIcon />
                        </span>
                        <span className="truncate">{c.file_name}</span>
                      </div>
                    </td>
                    <td>{c.file_type.toUpperCase()}</td>
                    <td className={c.score === null ? "muted" : undefined}>{c.score ?? "—"}</td>
                    <td>
                      <ResultPill check={c} />
                    </td>
                    <td className={c.finished_at ? undefined : "muted"}>{c.finished_at ? when(c.finished_at) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </section>

      <Modal open={adding} title="Check files" onClose={() => setAdding(false)}>
        <UploadDialog
          onCancel={() => setAdding(false)}
          onUpload={async (files) => {
            const made = await uploadChecks(token, files);
            setAdding(false);
            setBatch(made.map((c) => c.id));
            setNotice(info(`Checking ${made.length} ${made.length === 1 ? "file" : "files"}…`));
            await load();
          }}
        />
      </Modal>

      {current && (
        <CheckSheet key={current.id} title={current.file_name} version={`${current.status}:${current.finished_at}`}
          load={() => getCheck(token, current.id)} loadMarkdown={() => checkMarkdown(token, current.id)}
          onClose={close} onSessionEnded={onSessionEnded} />
      )}
    </div>
  );
}

/** Pick or drop files; each must be a PDF or PowerPoint file. */
function UploadDialog({ onCancel, onUpload }: { onCancel: () => void; onUpload: (files: File[]) => Promise<void> }) {
  const [files, setFiles] = useState<File[]>([]);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!files.length) {
      setFieldError("Choose at least one file.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onUpload(files);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't upload the files.");
      setBusy(false);
    }
  }

  return (
    <form noValidate onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <FileDrop files={files} onChange={(f) => { setFiles(f); setFieldError(null); }} accept={ACCEPT} allowed={isCheckable}
          label="Files to check" error={fieldError}
          wrongMessage={(names) => `${names.join(", ")}: only PDF and PowerPoint files (.pdf, .pptx, .pptm) can be checked.`} />
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy || files.length === 0}>
          <UploadIcon />
          {busy ? "Uploading…" : files.length > 1 ? `Check ${files.length} files` : "Check file"}
        </button>
      </div>
    </form>
  );
}
