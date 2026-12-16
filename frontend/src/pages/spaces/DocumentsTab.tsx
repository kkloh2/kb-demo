import { useCallback, useEffect, useState } from "react";
import { isWaiting, spaceDocCheck, spaceDocMarkdown } from "../../api/docChecker";
import {
  deleteDocuments,
  documentFile,
  folderLabel,
  listDocuments,
  plural,
  submitDocuments,
  STATUS_LABEL,
  type SpaceDetail,
  type SpaceDocument,
} from "../../api/spaces";
import { bytes } from "../../api/knowledgeBases";
import { timeAgo } from "../../lib/time";
import { Alert, Confirm, ErrorMessage, success, useErrors, type Message } from "../../components/common";
import { EditIcon, EyeIcon, FileIcon, ReportIcon, SearchIcon, SendIcon, TrashIcon, UploadIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SelectAll } from "../../components/SelectAll";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";
import { CheckSheet } from "../doc-checker/CheckSheet";
import { FileViewer, VIEWABLE } from "../kb/FileViewer";
import { DocumentDialog } from "./DocumentDialog";
import { DOC_STATUSES, DocStatusPill } from "./pills";
import { UploadDialog } from "./UploadDialog";

type View = "published" | "in_progress";
const DOC_COLUMNS = { name: {}, location: {}, status: {}, version: { desc: true }, size: { desc: true }, updated: { desc: true } };

/** How often to look again while the document checker is still working on some files. */
const CHECK_POLL_MS = 5000;

/** The document checker's result can be opened once it has one (a score, or why it couldn't check). */
const reportReady = (d: SpaceDocument) => !!d.check && !isWaiting(d.check);

/** A document's folder as a path, like a knowledge base's synced files: "/" is the top level. */
const pathOf = (folder: string) => `/${folder}`;

async function save(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/**
 * The space's documents, one flat list at a time, laid out like a knowledge base's synced files.
 * Published: each document's approved version, narrowed down by search and metadata (all viewers see). In progress: what isn't approved yet
 * (drafts, waiting, changes requested, rejected), for makers and checkers. Each PDF or PowerPoint
 * version is scored by the document checker in the background, as a knowledge base's files are.
 */
export function DocumentsTab({ token, space, view, initialChosen = [], onChanged, onUploaded, onSessionEnded }: {
  token: string;
  space: SpaceDetail;
  view: View;
  initialChosen?: string[]; // In progress: what was just uploaded, ticked ready to submit
  onChanged: () => void;
  onUploaded: (ids: string[]) => void;
  onSessionEnded: (m: string) => void;
}) {
  const published = view === "published";
  const canUpload = space.access.upload;
  const [status, setStatus] = useState("");
  const [meta, setMeta] = useState<Record<string, string>>({}); // label -> value
  const [notice, setNotice] = useState<Message | null>(null);
  const [open, setOpen] = useState<SpaceDocument | null>(null); // the Edit pop-up
  const [previewing, setPreviewing] = useState<SpaceDocument | null>(null);
  const [reporting, setReporting] = useState<SpaceDocument | null>(null); // the document check's side sheet
  const [uploading, setUploading] = useState<{ target: SpaceDocument | null } | null>(null);
  const [picked, setPicked] = useState(0); // files picked in Add content / new version
  const [discarding, setDiscarding] = useState(false); // closing it with files picked: asked first
  const [deleting, setDeleting] = useState<SpaceDocument | null>(null);
  const [chosen, setChosen] = useState<Set<string>>(() => new Set(initialChosen)); // In progress: ticked to submit
  const [submitting, setSubmitting] = useState<SpaceDocument[] | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  // The server pages, searches and sorts, and works out the metadata filters.
  const list = useServerList(
    (p) => listDocuments(token, space.id, p, { view, status: published ? "" : status, meta }),
    DOC_COLUMNS, { key: "name", dir: "asc" }, fail, { status, meta },
  );
  const { rows, sort, toggle, pager } = list;
  const facets = list.data?.facets ?? [];

  const changed = useCallback(
    (message?: string) => {
      if (message) setNotice(success(message));
      list.reload();
      onChanged();
    },
    // list.reload is stable
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [onChanged],
  );
  const load = list.reload;
  const closePreview = useCallback(() => setPreviewing(null), []);
  const closeReport = useCallback(() => setReporting(null), []);
  // While the checker works on files shown here, look again now and then.
  const checking = rows.some((d) => d.check && isWaiting(d.check));
  useEffect(() => {
    if (!checking) return;
    const id = window.setInterval(() => void load(), CHECK_POLL_MS);
    return () => window.clearInterval(id);
  }, [checking, load]);
  // The open report follows its row as it's loaded again (e.g. the check finished).
  const reported = reporting ? (rows.find((d) => d.id === reporting.id) ?? reporting) : null;
  const endUpload = () => {
    setDiscarding(false);
    setPicked(0);
    setUploading(null);
  };
  // Cancel, the X or Escape: straight out with nothing picked, otherwise ask first.
  const cancelUpload = () => (picked ? setDiscarding(true) : endUpload());
  // In progress: makers tick drafts, rejected documents and ones back for changes on this page, and submit them.
  const selectable = !published && canUpload;
  const tickable = rows.filter((d) => d.actions.submit);
  const ticked = tickable.filter((d) => chosen.has(d.id));
  const tick = (id: string) =>
    setChosen((c) => {
      const next = new Set(c);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const filtered = list.searching || Object.keys(meta).length > 0 || (!published && !!status);
  const empty = list.data !== null && list.total === 0;

  return (
    <section className="panel" aria-label={published ? "Published content" : "Documents in progress"}>
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
            placeholder="Search by name or path" aria-label="Search by name or path" />
        </label>
        {!published && (
          <label className="filter">
            <span className="visually-hidden">Status</span>
            <Select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              {DOC_STATUSES.filter((s) => s !== "approved").map((s) => (
                <option key={s} value={s}>
                  {STATUS_LABEL[s]}
                </option>
              ))}
            </Select>
          </label>
        )}
        {facets.map((f) => (
          <label key={f.label} className="filter">
            <span className="visually-hidden">{f.label}</span>
            <Select value={meta[f.label] ?? ""}
              onChange={(e) => {
                const v = e.target.value;
                setMeta(({ [f.label]: _, ...rest }) => (v ? { ...rest, [f.label]: v } : rest));
              }}>
              <option value="">{`All ${f.label.toLowerCase()}`}</option>
              {f.values.map(({ value: v, count: n }) => (
                <option key={v} value={v}>
                  {`${v} (${n})`}
                </option>
              ))}
            </Select>
          </label>
        ))}
        {selectable && (
          <div className="panel__actions toolbar__action">
            <button type="button" className="btn-secondary" disabled={ticked.length === 0}
              onClick={() => setSubmitting(ticked)}>
              <SendIcon />
              Submit for approval
            </button>
            <button type="button" className="btn-primary" onClick={() => setUploading({ target: null })}>
              <UploadIcon />
              Add content
            </button>
          </div>
        )}
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading documents…</p>
      ) : empty && !filtered ? (
        <p className="admin-message">{published ? "Nothing is published yet." : "Nothing in progress."}</p>
      ) : empty ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              {selectable && <col style={{ width: "44px" }} />}
              <col style={{ width: "28%" }} />
              <col />
              {!published && <col style={{ width: "140px" }} />}
              <col style={{ width: "124px" }} />
              <col style={{ width: "100px" }} />
              <col style={{ width: "175px" }} />
              <col style={{ width: published ? "96px" : "160px" }} />
            </colgroup>
            <thead>
              <tr>
                {selectable && (
                  <th scope="col">
                    <SelectAll total={tickable.length} chosen={ticked.length}
                      onChange={(on) => setChosen(on ? new Set(tickable.map((d) => d.id)) : new Set())} />
                  </th>
                )}
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Path" sortKey="location" sort={sort} onSort={toggle} />
                {!published && <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />}
                <SortHeader label="Version" sortKey="version" sort={sort} onSort={toggle} />
                <SortHeader label="Size" sortKey="size" sort={sort} onSort={toggle} />
                <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((d) => (
                <tr key={d.id} className={previewing?.id === d.id || reporting?.id === d.id || chosen.has(d.id) ? "row--selected" : undefined}>
                  {selectable && (
                    <td>
                      {d.actions.submit && (
                        <input type="checkbox" className="row-check" aria-label={`Select ${d.filename}`}
                          checked={chosen.has(d.id)} onChange={() => tick(d.id)} />
                      )}
                    </td>
                  )}
                  <td>
                    <div className="item-name">
                      <span className="item-name__icon">
                        <FileIcon />
                      </span>
                      <span className="truncate">{d.filename}</span>
                    </div>
                  </td>
                  <td className="truncate muted">{pathOf(d.folder)}</td>
                  {!published && (
                    <td>
                      <DocStatusPill status={d.status} />
                    </td>
                  )}
                  <td>{d.version}</td>
                  <td className="muted">{bytes(d.size_bytes)}</td>
                  <td className="muted">{timeAgo(d.updated_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`View ${d.filename}`}
                      disabled={!VIEWABLE.test(d.filename)} onClick={() => { setReporting(null); setPreviewing(d); }}>
                      <EyeIcon />
                    </button>
                    <button type="button" className="row-btn" aria-label={`Open the document check for ${d.filename}`}
                      disabled={!reportReady(d)} onClick={() => { setPreviewing(null); setReporting(d); }}>
                      <ReportIcon />
                    </button>
                    {/* Published content is for viewing: editing and new files happen in In progress. */}
                    {!published && (
                      <>
                        <button type="button" className="row-btn" aria-label={`Edit the metadata of ${d.filename}`}
                          disabled={!d.actions.edit} onClick={() => setOpen(d)}>
                          <EditIcon />
                        </button>
                        <button type="button" className="row-btn row-btn--danger" aria-label={`Delete ${d.filename}`}
                          disabled={!d.actions.delete} onClick={() => setDeleting(d)}>
                          <TrashIcon />
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager {...pager} />
        </>
      )}

      {previewing && (
        <FileViewer key={previewing.id} name={previewing.filename}
          load={() => documentFile(token, space.id, previewing.id, published && !previewing.latest)}
          onClose={closePreview} onSessionEnded={onSessionEnded} />
      )}
      {reported && (
        <CheckSheet key={`report:${reported.id}`} title={reported.filename}
          version={`${reported.version}:${reported.check?.status}:${reported.check?.finished_at}`}
          load={() => spaceDocCheck(token, space.id, reported.id, published && !reported.latest)}
          loadMarkdown={() => spaceDocMarkdown(token, space.id, reported.id, published && !reported.latest)}
          onClose={closeReport} onSessionEnded={onSessionEnded} />
      )}

      <Modal open={open !== null} title="Edit metadata" onClose={() => setOpen(null)}>
        {open && (
          <DocumentDialog key={open.id} token={token} spaceId={space.id} documentId={open.id}
            onCancel={() => setOpen(null)} onSaved={(m) => { setOpen(null); changed(m); }} onSessionEnded={onSessionEnded} />
        )}
      </Modal>

      <Modal open={uploading !== null}
        title={uploading?.target ? "Upload a new version" : "Add content"} onClose={cancelUpload}>
        {uploading && (
          <UploadDialog token={token} spaceId={space.id} target={uploading.target} onPicked={setPicked}
            onCancel={cancelUpload} onSessionEnded={onSessionEnded}
            onUploaded={(made, leftOut) => {
              endUpload();
              const count = (o: string) => made.filter((d) => d.outcome === o).length;
              const parts = [
                count("new") && plural(count("new"), "new document", "new documents"),
                count("version") && plural(count("version"), "new version", "new versions"),
                count("replaced") && plural(count("replaced"), "replaced draft", "replaced drafts"),
              ].filter(Boolean);
              const text = `Uploaded ${plural(made.length, "file", "files")}: ${parts.join(", ")}.` +
                (leftOut ? ` Left out ${plural(leftOut, "file", "files")} (hidden, empty or not an allowed type).` : "");
              setNotice(success(text));
              setChosen(new Set(made.map((m) => m.id))); // ready to submit together
              void load(); // already on In progress: the switch below doesn't reload it
              onUploaded(made.map((m) => m.id));
            }} />
        )}
      </Modal>

      <Modal open={discarding} title="Discard files" onClose={() => setDiscarding(false)}>
        {discarding && (
          <Confirm
            message={`Discard ${plural(picked, "picked file", "picked files")}? Nothing is uploaded.`}
            confirmLabel="Discard"
            cancelLabel="Keep adding"
            icon={<TrashIcon />}
            onCancel={() => setDiscarding(false)}
            onConfirm={async () => endUpload()}
          />
        )}
      </Modal>

      <Modal open={submitting !== null} title="Submit for approval" onClose={() => setSubmitting(null)}>
        {submitting && (
          <Confirm
            message={`Submit ${submitting.length === 1 ? submitting[0].filename : plural(submitting.length, "document", "documents")} for approval? The space's checkers decide on the Approvals page. Until then the ${submitting.length === 1 ? "document is" : "documents are"} locked.`}
            confirmLabel="Submit"
            busyLabel="Submitting…"
            icon={<SendIcon />}
            danger={false}
            onCancel={() => setSubmitting(null)}
            onConfirm={async () => {
              await submitDocuments(token, space.id, submitting);
              setSubmitting(null);
              setChosen(new Set());
              changed(`Submitted ${submitting.length === 1 ? submitting[0].filename : plural(submitting.length, "document", "documents")} for approval.`);
            }}
          />
        )}
      </Modal>

      <Modal open={deleting !== null} title="Delete document" onClose={() => setDeleting(null)}>
        {deleting && (
          <Confirm
            message={`Delete ${deleting.filename} and all its versions? It disappears from the space; it's kept on record.`}
            confirmLabel="Delete"
            busyLabel="Deleting…"
            icon={<TrashIcon />}
            onCancel={() => setDeleting(null)}
            onConfirm={async () => {
              await deleteDocuments(token, space.id, [deleting.id]);
              if (open?.id === deleting.id) setOpen(null);
              setDeleting(null);
              changed(`Deleted ${deleting.filename}.`);
            }}
          />
        )}
      </Modal>
    </section>
  );
}

export { bytes, folderLabel, save };
