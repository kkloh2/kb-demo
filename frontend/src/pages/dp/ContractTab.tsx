import { useCallback, useRef, useState } from "react";
import { listContractColumns, listPortTables, type DpDetail as Dp, type PortKind, type PortTable } from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { ErrorMessage } from "../../components/common";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { EyeIcon, SearchIcon, TableIcon } from "../../components/Icons";
import { SideSheet } from "../../components/SideSheet";
import { SortHeader } from "../../components/Sort";

const COLUMNS = { position: {}, name: {}, description: {} };

/** A table's columns: Column | Description, a page at a time from the server (in the contract's order
 *  until a header is sorted). */
function ColumnTable({ token, dpId, fileId, table, onSessionEnded }: {
  token: string;
  dpId: string;
  fileId: string;
  table: string; // physical name
  onSessionEnded: (m: string) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const ended = useRef(onSessionEnded);
  ended.current = onSessionEnded;
  const fail = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) ended.current(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  }, []);
  const list = useServerList((p) => listContractColumns(token, dpId, fileId, table, p), COLUMNS,
    { key: "position", dir: "asc" }, fail, { fileId, table });
  const { rows, sort, toggle, pager } = list;

  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (list.data === null) return <p className="admin-message">Loading columns…</p>;
  return (
    <>
      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
            placeholder="Search columns" aria-label="Search columns" />
        </label>
      </div>
      {list.total === 0 ? (
        <p className="admin-message">{list.searching ? "Nothing matches." : "No columns in this table."}</p>
      ) : (
      <>
      <table className="data-table data-table--wrap">
        <colgroup>
          <col style={{ width: "28%" }} />
          <col />
        </colgroup>
        <thead>
          <tr>
            <SortHeader label="Column" sortKey="name" sort={sort} onSort={toggle} />
            <SortHeader label="Description" sortKey="description" sort={sort} onSort={toggle} />
          </tr>
        </thead>
        <tbody>
          {rows.map((c) => (
            <tr key={c.name}>
              <td>{c.name}</td>
              <td className={c.description ? undefined : "muted"}>{c.description || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager {...pager} />
      </>
      )}
    </>
  );
}

const TABLES = { schema: {}, name: {}, description: {}, columns: {} };

/** Every table in the port contracts of one kind: Schema | Table | Description | Columns, a page at a time from the
 *  server. A row's View button opens the table's columns in a side sheet. */
function TableList({ token, dpId, kind, viewing, onOpen, onSessionEnded }: {
  token: string;
  dpId: string;
  kind: PortKind;
  viewing: PortTable | null;
  onOpen: (t: PortTable) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const ended = useRef(onSessionEnded);
  ended.current = onSessionEnded;
  const fail = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) ended.current(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  }, []);
  const list = useServerList((p) => listPortTables(token, dpId, kind, p), TABLES,
    { key: "schema", dir: "asc" }, fail, { kind });
  const { rows, sort, toggle, pager } = list;

  if (error) return <ErrorMessage>{error}</ErrorMessage>;
  if (list.data === null) return <p className="admin-message">Loading tables…</p>;
  if (list.total === 0 && !list.searching)
    return <p className="admin-message">No {kind === "INPUT" ? "input" : "output"} tables.</p>;
  return (
    <>
      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)}
            placeholder="Search tables" aria-label="Search tables" />
        </label>
      </div>
      {list.total === 0 ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <>
          <table className="data-table data-table--wrap">
            <colgroup>
              <col style={{ width: "20%" }} />
              <col style={{ width: "20%" }} />
              <col />
              <col style={{ width: "130px" }} />
              <col style={{ width: "64px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="Schema" sortKey="schema" sort={sort} onSort={toggle} />
                <SortHeader label="Table" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Description" sortKey="description" sort={sort} onSort={toggle} />
                <SortHeader label="Columns" sortKey="columns" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((t) => (
                <tr key={`${t.file_id}:${t.physical_name}`}
                  className={same(viewing, t) ? "row--selected" : undefined}>
                  <td className="truncate">{t.schema_name}</td>
                  <td className="truncate">{t.name}</td>
                  <td className={t.description ? undefined : "muted"}>{t.description || "—"}</td>
                  <td>{t.columns}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`View ${t.name}`} onClick={() => onOpen(t)}>
                      <EyeIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager {...pager} />
        </>
      )}
    </>
  );
}

const same = (a: PortTable | null, b: PortTable) =>
  a !== null && a.file_id === b.file_id && a.physical_name === b.physical_name;

/** The Input contract or Output contract tab: the list of tables; a table's columns open in a side
 *  sheet beside it (the list stays as it was). */
export function ContractTab({ token, dp, kind, onSessionEnded }: {
  token: string;
  dp: Dp;
  kind: PortKind;
  onSessionEnded: (m: string) => void;
}) {
  const label = kind === "INPUT" ? "Input contract" : "Output contract";
  const [viewing, setViewing] = useState<PortTable | null>(null);
  const close = useCallback(() => setViewing(null), []);

  return (
    <section className="panel" aria-label={label}>
      <TableList token={token} dpId={dp.id} kind={kind} viewing={viewing} onOpen={setViewing}
        onSessionEnded={onSessionEnded} />
      {viewing && (
        <SideSheet title={`${viewing.schema_name} / ${viewing.name}`} icon={<TableIcon />} onClose={close}>
          <div className="dp-columns">
            <ColumnTable key={`${viewing.file_id}:${viewing.physical_name}`} token={token} dpId={dp.id}
              fileId={viewing.file_id} table={viewing.physical_name} onSessionEnded={onSessionEnded} />
          </div>
        </SideSheet>
      )}
    </section>
  );
}
