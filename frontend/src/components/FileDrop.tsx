import { useRef, useState, type DragEvent } from "react";
import { bytes } from "../api/knowledgeBases";
import { AlertIcon, CloseIcon, FileIcon, UploadIcon } from "./Icons";
import { Pager } from "./Pager";

/**
 * Pick or drop files (see the FILES section in ui.css), laid out like a space's Add content: a drop
 * zone with a "Choose files" button, a message under it for files that can't be used, and the
 * chosen files as a paged Name | Size list with a × each. The same file isn't added twice.
 * `error` is the owner's own message for the field. The owner gives the field its visible label.
 */
export function FileDrop({ files, onChange, accept, allowed, wrongMessage, error, label = "Files", disabled = false }: {
  files: File[];
  onChange: (files: File[]) => void;
  accept: string;
  allowed: (name: string) => boolean;
  /** What to say about files that can't be used, e.g. "a.txt: only PDF files can be used." */
  wrongMessage: (names: string[]) => string;
  error?: string | null;
  label?: string; // the file input's accessible name
  disabled?: boolean;
}) {
  const [wrong, setWrong] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const input = useRef<HTMLInputElement>(null);

  function add(list: FileList | null) {
    const picked = Array.from(list ?? []);
    const bad = picked.filter((f) => !allowed(f.name));
    setWrong(bad.length ? wrongMessage(bad.map((f) => f.name)) : null);
    const keyOf = (f: File) => `${f.name}:${f.size}`;
    const have = new Set(files.map(keyOf));
    onChange([...files, ...picked.filter((f) => allowed(f.name) && !have.has(keyOf(f)))]);
    if (input.current) input.current.value = "";
  }

  function drop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setOver(false);
    if (!disabled) add(e.dataTransfer.files);
  }

  // The chosen files, a page at a time (removing the last one on a page steps back a page).
  const pageCount = Math.max(1, Math.ceil(files.length / pageSize));
  const shown = Math.min(page, pageCount);
  const onPage = files.slice((shown - 1) * pageSize, shown * pageSize);

  const message = wrong ?? error;
  return (
    <>
      <div className={`drop-zone${over ? " drop-zone--over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
        <UploadIcon />
        <span>Drop files here</span>
        <span className="upload-picks">
          <button type="button" className="btn-secondary" disabled={disabled} onClick={() => input.current?.click()}>
            <UploadIcon />
            Choose files
          </button>
        </span>
      </div>
      <input ref={input} type="file" hidden multiple accept={accept} aria-label={label} onChange={(e) => add(e.target.files)} />
      {message && (
        <span className="field-error" role="alert">
          <AlertIcon />
          {message}
        </span>
      )}
      {files.length > 0 && (
        <div className="file-list">
          <table className="data-table data-table--compact">
            <colgroup>
              <col />
              <col style={{ width: "100px" }} />
              <col style={{ width: "56px" }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">Size</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {onPage.map((f) => (
                <tr key={`${f.name}:${f.size}`}>
                  <td>
                    <div className="item-name">
                      <span className="item-name__icon">
                        <FileIcon />
                      </span>
                      <span className="truncate">{f.name}</span>
                    </div>
                  </td>
                  <td className="muted">{bytes(f.size)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Remove ${f.name}`} disabled={disabled}
                      onClick={() => onChange(files.filter((x) => x !== f))}>
                      <CloseIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager page={shown} pageCount={pageCount} pageSize={pageSize} setPage={setPage}
            setPageSize={(n) => { setPageSize(n); setPage(1); }} />
        </div>
      )}
    </>
  );
}
