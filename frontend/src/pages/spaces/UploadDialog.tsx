import { useEffect, useRef, useState, type DragEvent } from "react";
import { ApiError } from "../../api/http";
import { bytes } from "../../api/knowledgeBases";
import { ALLOWED, extOf, plural, uploadDocuments, type SpaceDocument } from "../../api/spaces";
import { Alert } from "../../components/common";
import { Pager } from "../../components/Pager";
import { AlertIcon, CloseIcon, FileIcon, FolderIcon, UploadIcon } from "../../components/Icons";

const MAX_FILES = 200; // the server's spaces_max_files_per_upload

type Picked = { file: File; path: string }; // path in the space: "Policies/2026/a.pdf", or just "a.pdf" at the top

const usable = (f: File) => !f.name.startsWith(".") && f.size > 0 && ALLOWED.includes(extOf(f.name));

/** "Policies/2026/a.pdf" → "/Policies/2026", shown like a knowledge base's synced files ("/" is the top). */
const folderPath = (path: string) => `/${path.split("/").slice(0, -1).join("/")}`;

/** Everything dropped: files at the top, and folders with their own structure kept. */
async function dropped(items: DataTransferItemList): Promise<Picked[]> {
  const out: Picked[] = [];
  const walk = async (entry: FileSystemEntry, prefix: string): Promise<void> => {
    if (entry.isFile) {
      const file = await new Promise<File>((ok, fail) => (entry as FileSystemFileEntry).file(ok, fail));
      out.push({ file, path: prefix + file.name });
    } else if (entry.isDirectory) {
      const reader = (entry as FileSystemDirectoryEntry).createReader();
      for (;;) { // a reader hands back a batch at a time, until an empty one
        const batch = await new Promise<FileSystemEntry[]>((ok, fail) => reader.readEntries(ok, fail));
        if (!batch.length) break;
        for (const e of batch) await walk(e, `${prefix}${entry.name}/`);
      }
    }
  };
  const entries = Array.from(items).map((i) => i.webkitGetAsEntry()).filter((e): e is FileSystemEntry => e !== null);
  for (const e of entries) await walk(e, "");
  return out;
}

/**
 * Add content: files (at the top) or whole folders (their structure becomes each file's path), listed flat
 * like a knowledge base's synced files. A path already in the space becomes a new version of it.
 * With `target`, a new version of one document (same type).
 */
export function UploadDialog({ token, spaceId, target, onPicked, onCancel, onUploaded, onSessionEnded }: {
  token: string;
  spaceId: string;
  target: SpaceDocument | null;
  onPicked: (n: number) => void; // how many files are picked: closing then asks before dropping them
  onCancel: () => void;
  onUploaded: (made: SpaceDocument[], leftOut: number) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [picked, setPicked] = useState<Picked[]>([]);
  const [leftOut, setLeftOut] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [over, setOver] = useState(false);
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0); // each Upload click: its warning shows even if it was closed before
  const [busy, setBusy] = useState(false);
  const filesInput = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);

  useEffect(() => onPicked(picked.length), [picked.length, onPicked]);

  // The picked files, a page at a time (removing the last one on a page steps back a page).
  const pageCount = Math.max(1, Math.ceil(picked.length / pageSize));
  const shown = Math.min(page, pageCount);
  const onPage = picked.slice((shown - 1) * pageSize, shown * pageSize);

  // A folder picker needs the non-standard webkitdirectory attribute.
  useEffect(() => {
    folderInput.current?.setAttribute("webkitdirectory", "");
  }, []);

  function pick(list: FileList | null, fromFolder: boolean) {
    add(Array.from(list ?? []).map((file) => ({
      file,
      path: fromFolder && file.webkitRelativePath ? file.webkitRelativePath : file.name,
    })));
  }

  function add(all: Picked[]) {
    if (filesInput.current) filesInput.current.value = "";
    if (folderInput.current) folderInput.current.value = "";
    if (!all.length) return;
    setFieldError(null);
    setError(null);
    if (target) {
      const one = all.find(({ file }) => usable(file) && extOf(file.name) === extOf(target.filename));
      if (!one) {
        setFieldError(`Choose a ${extOf(target.filename)} file: a new version keeps the document's type.`);
        return;
      }
      setPicked([{ file: one.file, path: target.filename }]);
      return;
    }
    const ok = all.filter(({ file }) => usable(file));
    if (!ok.length) {
      setFieldError(`None of these files can be uploaded. Allowed: ${ALLOWED.join(", ")}.`);
      return;
    }
    const have = new Set(picked.map((p) => p.path));
    const merged = [...picked, ...ok.filter((p) => !have.has(p.path))];
    if (merged.length > MAX_FILES) {
      setFieldError(`Upload up to ${MAX_FILES} files at a time.`);
      return;
    }
    setPicked(merged);
    setLeftOut((n) => n + all.length - ok.length);
  }

  function drop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setOver(false);
    if (busy) return;
    if (target) pick(e.dataTransfer.files, false);
    else dropped(e.dataTransfer.items).then(add).catch(() => setFieldError("Those files couldn't be read. Try Choose files or Choose folder."));
  }

  async function upload() {
    setAttempt((n) => n + 1);
    if (!picked.length) return; // the button is off until something is picked
    setBusy(true);
    setError(null);
    try {
      const files = target
        ? picked.map(({ file, path }) => ({ file, path: [target.folder, path].filter(Boolean).join("/") }))
        : picked;
      onUploaded(await uploadDocuments(token, spaceId, files), leftOut);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Upload failed.");
      setBusy(false);
    }
  }

  return (
    <>
      <div className="modal__body">
        <Alert attempt={attempt} onClose={() => setError(null)}>{error}</Alert>
        <div className="form-stack">
          {target && (
            <div className="form-grid">
              <label className="form-field">
                <span>Document</span>
                <input value={target.filename} readOnly />
              </label>
              <label className="form-field">
                <span>Path</span>
                <input value={`/${target.folder}`} readOnly />
              </label>
            </div>
          )}

          <div className="form-field">
            <span>{target ? "File" : "Files"}</span>
            <div className={`drop-zone${over ? " drop-zone--over" : ""}`}
              onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
              <UploadIcon />
              <span>{target ? `Drop the new ${extOf(target.filename)} file here` : "Drop files or folders here"}</span>
              <span className="upload-picks">
                <button type="button" className="btn-secondary" disabled={busy} onClick={() => filesInput.current?.click()}>
                  <UploadIcon />
                  {target ? "Choose file" : "Choose files"}
                </button>
                {!target && (
                  <button type="button" className="btn-secondary" disabled={busy} onClick={() => folderInput.current?.click()}>
                    <FolderIcon />
                    Choose folder
                  </button>
                )}
              </span>
            </div>
            <input ref={filesInput} type="file" hidden multiple={!target} aria-label={target ? "File" : "Files"}
              accept={target ? extOf(target.filename) : ALLOWED.join(",")} onChange={(e) => pick(e.target.files, false)} />
            <input ref={folderInput} type="file" hidden multiple aria-label="Folder" onChange={(e) => pick(e.target.files, true)} />
            {fieldError && (
              <span className="field-error" role="alert">
                <AlertIcon />
                {fieldError}
              </span>
            )}
          </div>

          {leftOut > 0 && (
            <Alert tone="warn" onClose={() => setLeftOut(0)}>
              {`Left out ${plural(leftOut, "file", "files")}: hidden, empty or not an allowed type.`}
            </Alert>
          )}

          {picked.length > 0 && (
            <div className="upload-list">
              <table className="data-table data-table--compact">
                <colgroup>
                  <col />
                  {!target && <col />}
                  <col style={{ width: "100px" }} />
                  <col style={{ width: "56px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <th scope="col">Name</th>
                    {!target && <th scope="col">Path</th>}
                    <th scope="col">Size</th>
                    <th scope="col">
                      <span className="visually-hidden">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {onPage.map((p) => (
                    <tr key={p.path}>
                      <td>
                        <div className="item-name">
                          <span className="item-name__icon">
                            <FileIcon />
                          </span>
                          <span className="truncate">{p.file.name}</span>
                        </div>
                      </td>
                      {!target && <td className="truncate muted">{folderPath(p.path)}</td>}
                      <td className="muted">{bytes(p.file.size)}</td>
                      <td className="row-actions">
                        <button type="button" className="row-btn" aria-label={`Remove ${p.path}`} disabled={busy}
                          onClick={() => setPicked((all) => all.filter((x) => x !== p))}>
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
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="btn-primary" disabled={busy || !picked.length} onClick={() => void upload()}>
          <UploadIcon />
          {busy ? "Uploading…" : target ? "Upload new version" : "Upload"}
        </button>
      </div>
    </>
  );
}
