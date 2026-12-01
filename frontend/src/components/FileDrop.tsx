import { useRef, useState, type DragEvent } from "react";
import { bytes } from "../api/knowledgeBases";
import { AlertIcon, CloseIcon, UploadIcon } from "./Icons";

/**
 * Pick or drop files (see the FILES section in ui.css): a drop zone, a message under it for files
 * that can't be used, and the chosen files with a × each. The same file isn't added twice.
 * `error` is the owner's own message for the field (e.g. "Choose at least one file.").
 */
export function FileDrop({ files, onChange, accept, allowed, wrongMessage, error, label = "Files" }: {
  files: File[];
  onChange: (files: File[]) => void;
  accept: string;
  allowed: (name: string) => boolean;
  /** What to say about files that can't be used, e.g. "a.txt: only PDF files can be used." */
  wrongMessage: (names: string[]) => string;
  error?: string | null;
  label?: string;
}) {
  const [wrong, setWrong] = useState<string | null>(null);
  const [over, setOver] = useState(false);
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

  function drop(e: DragEvent<HTMLLabelElement>) {
    e.preventDefault();
    setOver(false);
    add(e.dataTransfer.files);
  }

  const message = wrong ?? error;
  return (
    <>
      <label className={`drop-zone${over ? " drop-zone--over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
        <UploadIcon />
        <span>
          Drop files here or <span className="drop-zone__browse">browse</span>
        </span>
        <input ref={input} type="file" multiple accept={accept} aria-label={label} onChange={(e) => add(e.target.files)} />
      </label>
      {message && (
        <span className="field-error" role="alert">
          <AlertIcon />
          {message}
        </span>
      )}
      {files.length > 0 && (
        <table className="data-table data-table--compact file-list">
          <colgroup>
            <col />
            <col style={{ width: "100px" }} />
            <col style={{ width: "56px" }} />
          </colgroup>
          <thead>
            <tr>
              <th scope="col">File</th>
              <th scope="col">Size</th>
              <th scope="col">
                <span className="visually-hidden">Actions</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {files.map((f) => (
              <tr key={`${f.name}:${f.size}`}>
                <td className="truncate">{f.name}</td>
                <td className="muted">{bytes(f.size)}</td>
                <td className="row-actions">
                  <button type="button" className="row-btn" aria-label={`Remove ${f.name}`}
                    onClick={() => onChange(files.filter((x) => x !== f))}>
                    <CloseIcon />
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
