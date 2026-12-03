import { useCallback, useEffect, useState } from "react";
import { isWaiting, kbChecks, kbItemCheck, kbItemMarkdown, type KbCheck } from "../../api/docChecker";
import { bytes, itemFile, listItems, type Item, type ItemStatus, type KbDetail as Kb } from "../../api/knowledgeBases";
import { ErrorMessage, useErrors } from "../../components/common";
import { timeAgo } from "../../lib/time";
import { EyeIcon, FileIcon, ReportIcon, SearchIcon } from "../../components/Icons";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { Select } from "../../components/Select";
import { SortHeader } from "../../components/Sort";
import { CheckSheet } from "../doc-checker/CheckSheet";
import { FileViewer, VIEWABLE } from "./FileViewer";
import { ItemStatusPill, itemLabel } from "./pills";

/** Statuses a file in the knowledge base can have (Deleted files are no longer in it). */
const STATUSES: ItemStatus[] = ["ADDED", "MODIFIED", "UNMODIFIED", "FAILED", "SKIPPED", "BLOCKED"];

const folderOf = (path: string) => path.slice(0, path.lastIndexOf("/")) || "/";

function viewBlock(i: Item): string | null {
  if (!i.has_local_copy) return "No synced copy in Enterprise Data & Knowledge Portal";
  if (!VIEWABLE.test(i.name)) return "Only PDFs, images and text files can be viewed";
  return null;
}

/** How often to look again while the document checker is still working on some files. */
const CHECK_POLL_MS = 5000;

/** The document checker's result can be opened once it has one (a score, or why it couldn't check). */
const reportReady = (c: KbCheck | undefined) => !!c && !isWaiting(c);

// "updated": when the portal's copy or status last changed.
const ITEM_COLUMNS = { name: {}, path: {}, status: {}, size: { desc: true }, updated: { desc: true } };

/** Synced content: every file in the knowledge base, flattened, with a side viewer and each
 *  PDF or PowerPoint file's document check (scored in the background after each sync). */
export function SyncedContentTab({ token, kb, title = "Synced files", onSessionEnded }: {
  token: string;
  kb: Kb;
  title?: string; // e.g. the knowledge base's name, when shown inside a space
  onSessionEnded: (m: string) => void;
}) {
  const [status, setStatus] = useState("");
  const [viewing, setViewing] = useState<{ item: Item; show: "file" | "report" } | null>(null);
  const [checks, setChecks] = useState<Map<string, KbCheck>>(new Map());
  const { error, fail } = useErrors(onSessionEnded);

  // Paged, searched (path), filtered and sorted on the server; loaded again as syncs start and end.
  const list = useServerList((p) => listItems(token, kb.id, p, status), ITEM_COLUMNS, { key: "name", dir: "asc" }, fail,
    { status, synced: kb.last_sync_at, running: kb.running });
  const { rows, sort, toggle, pager } = list;
  const items = list.data ? rows : null;

  const loadChecks = useCallback(
    () => kbChecks(token, kb.id).then((all) => setChecks(new Map(all.map((c) => [c.item_id, c])))).catch(fail),
    [token, kb.id, fail],
  );
  useEffect(() => {
    void loadChecks();
  }, [loadChecks, kb.last_sync_at, kb.running]);
  const checking = [...checks.values()].some(isWaiting);
  useEffect(() => {
    if (!checking) return;
    const id = window.setInterval(() => void loadChecks(), CHECK_POLL_MS);
    return () => window.clearInterval(id);
  }, [checking, loadChecks]);

  const close = useCallback(() => setViewing(null), []);

  return (
    <section className="panel" aria-label={title}>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : items === null ? (
        <p className="admin-message">Loading files…</p>
      ) : (
        <>
          <div className="toolbar">
            <label className="search">
              <SearchIcon />
              <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder="Search by name or path"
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
          {list.total === 0 ? (
            <p className="admin-message">{list.searching || status ? "Nothing matches." : "No files synced yet."}</p>
          ) : (
            <>
              <table className="data-table">
                <colgroup>
                  <col style={{ width: "28%" }} />
                  <col />
                  <col style={{ width: "130px" }} />
                  <col style={{ width: "100px" }} />
                  <col style={{ width: "175px" }} />
                  <col style={{ width: "96px" }} />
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
                    const check = checks.get(i.item_id);
                    return (
                      <tr key={i.item_id} className={viewing?.item.item_id === i.item_id ? "row--selected" : undefined}>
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
                            disabled={blocked !== null} onClick={() => setViewing({ item: i, show: "file" })}>
                            <EyeIcon />
                          </button>
                          <button type="button" className="row-btn" aria-label={`Open the document check for ${i.name}`}
                            disabled={!reportReady(check)} onClick={() => setViewing({ item: i, show: "report" })}>
                            <ReportIcon />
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
      {viewing?.show === "file" && <FileViewer key={viewing.item.item_id} name={viewing.item.name}
        load={() => itemFile(token, kb.id, viewing.item.item_id)} onClose={close} onSessionEnded={onSessionEnded} />}
      {viewing?.show === "report" && (
        <CheckSheet key={`report:${viewing.item.item_id}`} title={viewing.item.name}
          version={`${checks.get(viewing.item.item_id)?.status}:${checks.get(viewing.item.item_id)?.finished_at}`}
          load={() => kbItemCheck(token, kb.id, viewing.item.item_id)}
          loadMarkdown={() => kbItemMarkdown(token, kb.id, viewing.item.item_id)}
          onClose={close} onSessionEnded={onSessionEnded} />
      )}
    </section>
  );
}
