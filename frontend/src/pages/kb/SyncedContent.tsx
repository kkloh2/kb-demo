import { useCallback, useEffect, useMemo, useState } from "react";
import { bytes, itemFile, listItems, type Item, type ItemStatus, type KbDetail as Kb } from "../../api/knowledgeBases";
import { ApiError } from "../../api/http";
import { Alert, ErrorMessage, useErrors } from "../../components/common";
import { timeAgo } from "../../lib/time";
import { DownloadIcon, EyeIcon, FileIcon, SearchIcon } from "../../components/Icons";
import { Pager, usePagination } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SideSheet } from "../../components/SideSheet";
import { SortHeader, useSort } from "../../components/Sort";
import { ItemStatusPill, itemLabel } from "./pills";

/** Statuses a file in the knowledge base can have (Deleted files are no longer in it). */
const STATUSES: ItemStatus[] = ["ADDED", "MODIFIED", "UNMODIFIED", "FAILED", "SKIPPED", "BLOCKED"];

/** What the browser can show by itself in the viewer. */
const VIEWABLE = /\.(pdf|png|jpe?g|gif|webp|txt)$/i;

const folderOf = (path: string) => path.slice(0, path.lastIndexOf("/")) || "/";

function viewBlock(i: Item): string | null {
  if (!i.has_local_copy) return "No synced copy in Data Hub";
  if (!VIEWABLE.test(i.name)) return "Only PDFs, images and text files can be viewed";
  return null;
}

/** Synced content: every file in the knowledge base, flattened, with a side viewer. */
export function SyncedContentTab({ token, kb, onSessionEnded }: { token: string; kb: Kb; onSessionEnded: (m: string) => void }) {
  const [items, setItems] = useState<Item[] | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [viewing, setViewing] = useState<Item | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  useEffect(() => {
    listItems(token, kb.id).then(setItems).catch(fail);
  }, [token, kb.id, kb.last_sync_at, kb.running, fail]);

  const filtered = useMemo(() => {
    const qy = query.trim().toLowerCase();
    return (items ?? []).filter((i) => (!qy || i.path.toLowerCase().includes(qy)) && (!status || i.status === status));
  }, [items, query, status]);
  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      name: { value: (i) => i.name },
      path: { value: (i) => folderOf(i.path) },
      status: { value: (i) => itemLabel(i.status) },
      size: { value: (i) => i.size, desc: true },
      updated: { value: (i) => i.synced_at, desc: true }, // when Data Hub's copy or status last changed
    },
    { key: "name", dir: "asc" },
  );
  const { rows, ...pager } = usePagination(sorted);
  const close = useCallback(() => setViewing(null), []);

  return (
    <section className="panel" aria-labelledby="kb-synced-title">
      <div className="panel__head">
        <h2 id="kb-synced-title" className="panel__title">
          Synced files{items ? ` (${items.length})` : ""}
        </h2>
      </div>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : items === null ? (
        <p className="admin-message">Loading files…</p>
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
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {itemLabel(s)}
                  </option>
                ))}
              </Select>
            </label>
          </div>
          {filtered.length === 0 ? (
            <p className="admin-message">{items.length ? "Nothing matches." : "No files synced yet."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col style={{ width: "28%" }} />
                  <col />
                  <col style={{ width: "130px" }} />
                  <col style={{ width: "100px" }} />
                  <col style={{ width: "175px" }} />
                  <col style={{ width: "64px" }} />
                </colgroup>
                <thead>
                  <tr>
                    <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                    <SortHeader label="Path" sortKey="path" sort={sort} onSort={toggle} />
                    <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                    <SortHeader label="Size" sortKey="size" sort={sort} onSort={toggle} />
                    <SortHeader label="Last updated" sortKey="updated" sort={sort} onSort={toggle} />
                    <th scope="col">
                      <span className="visually-hidden">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((i) => {
                    const blocked = viewBlock(i);
                    return (
                      <tr key={i.item_id} className={viewing?.item_id === i.item_id ? "row--selected" : undefined}>
                        <td>
                          <div className="item-name">
                            <span className="item-name__icon">
                              <FileIcon />
                            </span>
                            <span className="truncate">{i.name}</span>
                          </div>
                        </td>
                        <td className="truncate muted">{folderOf(i.path)}</td>
                        <td>
                          <ItemStatusPill status={i.status} />
                        </td>
                        <td className="muted">{bytes(i.size)}</td>
                        <td className="muted">{i.synced_at ? timeAgo(i.synced_at) : "—"}</td>
                        <td className="row-actions">
                          <button type="button" className="row-btn" aria-label={`View ${i.name}`}
                            disabled={blocked !== null} onClick={() => setViewing(i)}>
                            <EyeIcon />
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <Pager {...pager} />
            </>
          )}
        </>
      )}
      {viewing && <FileViewer key={viewing.item_id} token={token} kbId={kb.id} item={viewing} onClose={close}
        onSessionEnded={onSessionEnded} />}
    </section>
  );
}

/** The file in the side sheet: fetched with the session's token, shown by the browser's own viewer. */
function FileViewer({ token, kbId, item, onClose, onSessionEnded }: {
  token: string; kbId: number; item: Item; onClose: () => void; onSessionEnded: (m: string) => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    let made: string | null = null;
    itemFile(token, kbId, item.item_id)
      .then((blob) => {
        if (!live) return;
        made = URL.createObjectURL(blob);
        setUrl(made);
      })
      .catch((e) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
        else setError(e instanceof Error ? e.message : "Couldn't open the file.");
      });
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [token, kbId, item.item_id, onSessionEnded]);

  function download() {
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = item.name;
    a.click();
  }

  return (
    <SideSheet title={item.name} icon={<FileIcon />} onClose={onClose}
      actions={
        <button type="button" className="icon-btn" aria-label={`Download ${item.name}`} disabled={!url}
          onClick={download}>
          <DownloadIcon />
        </button>
      }>
      {error ? (
        <div className="side-sheet__message">
          <Alert>{error}</Alert>
        </div>
      ) : !url ? (
        <p className="admin-message">Loading…</p>
      ) : (
        <iframe className="side-sheet__frame" src={url} title={item.name} />
      )}
    </SideSheet>
  );
}
