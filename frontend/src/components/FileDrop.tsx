import { useRef, useState, type DragEvent } from "react";
import { bytes } from "../api/knowledgeBases";
import { AlertIcon, CloseIcon, FileIcon, UploadIcon } from "./Icons";

/** At most this many files at a time (the backend's approvals.MAX_FILES). */
export const MAX_FILES = 10;

/**
 * Pick or drop files (see the FILES section in ui.css), laid out like a space's Add content: a drop
 * zone with a "Choose files" button, a message under it for files that can't be used, and the
 * chosen files as a Name | Size list with a × each: at most `max` of them, so no paging (Choose files
 * is disabled once it's full). The same file isn't added twice. With `max` 1 it takes one file, and
 * picking another replaces it. `error` is the owner's own message
 * for the field. The owner gives the field its visible label.
 */
export function FileDrop({ files, onChange, accept, allowed, wrongMessage, error, label = "Files", disabled = false,
  max = MAX_FILES }: {
  files: File[];
  onChange: (files: File[]) => void;
  accept: string;
  allowed: (name: string) => boolean;
  /** What to say about files that can't be used, e.g. "a.txt: only PDF files can be used." */
  wrongMessage: (names: string[]) => string;
  error?: string | null;
  label?: string; // the file input's accessible name
  disabled?: boolean;
  max?: number;
}) {
  const [wrong, setWrong] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const single = max === 1;
  const full = !single && files.length >= max;

  function add(list: FileList | null) {
    const picked = Array.from(list ?? []);
    const bad = picked.filter((f) => !allowed(f.name));
    const keyOf = (f: File) => `${f.name}:${f.size}`;
    const have = new Set(files.map(keyOf));
    const fresh = picked.filter((f) => allowed(f.name) && !have.has(keyOf(f)));
    if (single) {
      const ok = picked.filter((f) => allowed(f.name));
      setWrong(bad.length ? wrongMessage(bad.map((f) => f.name)) : picked.length > 1 ? "Add one file." : null);
      if (ok.length === 1 && picked.length === 1) onChange(ok);
      if (input.current) input.current.value = "";
      return;
    }
    const room = Math.max(0, max - files.length);
    setWrong(bad.length ? wrongMessage(bad.map((f) => f.name))
      : fresh.length > room ? `Add at most ${max} files at a time.` : null);
    onChange([...files, ...fresh.slice(0, room)]);
    if (input.current) input.current.value = "";
  }

  function drop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setOver(false);
    if (!disabled) add(e.dataTransfer.files);
  }

  const message = wrong ?? error;
  return (
    <>
      <div className={`drop-zone${over ? " drop-zone--over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
        <UploadIcon />
        <span>{single ? "Drop a file here" : "Drop files here"}</span>
        <span className="upload-picks">
          <button type="button" className="btn-secondary" disabled={disabled || full} onClick={() => input.current?.click()}>
            <UploadIcon />
            {single ? "Choose file" : "Choose files"}
          </button>
        </span>
      </div>
      <input ref={input} type="file" hidden multiple={!single} accept={accept} aria-label={label} onChange={(e) => add(e.target.files)} />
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
              {files.map((f) => (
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
                      onClick={() => { onChange(files.filter((x) => x !== f)); setWrong(null); }}>
                      <CloseIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
