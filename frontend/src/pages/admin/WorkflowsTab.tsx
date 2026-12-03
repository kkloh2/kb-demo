import { useCallback, useEffect, useState } from "react";
import { ApiError } from "../../api/http";
import {
  checkFlow,
  createWorkflow,
  getWorkflow,
  listStepTypes,
  listWorkflows,
  NEW_FLOW,
  publishWorkflow,
  type StepBrief,
  type StepType,
  type Workflow,
} from "../../api/workflows";
import { Alert, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { CheckIcon, EditIcon, EyeIcon, PlusIcon, RestoreIcon, SearchIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { SortHeader, useSort } from "../../components/Sort";
import type { AdminTabProps } from "../AdminPage";
import { StepsTable } from "../approvals/StepsTable";
import "../../styles/spaces.css";

/** "on" of each step, read from a flow's JSON (for the steps table). */
function onOf(definition: unknown): Record<string, Record<string, string>> {
  const steps = (definition as { steps?: { id: string; on?: Record<string, string> }[] })?.steps ?? [];
  return Object.fromEntries(steps.map((s) => [s.id, s.on ?? {}]));
}

/** A checked flow: its steps, where each goes next, its name and code, and what it's for. */
interface Checked {
  steps: StepBrief[];
  on: Record<string, Record<string, string>>;
  kind: string;
  name: string;
  code: string;
}

function checkedOf(definition: unknown, kind: string, steps: StepBrief[]): Checked {
  const d = (definition ?? {}) as { name?: unknown; code?: unknown };
  return { steps, on: onOf(definition), kind, name: String(d.name ?? ""), code: String(d.code ?? "") };
}

const COLUMNS = { name: {}, kind: {}, steps: {}, version: { desc: true }, used: { desc: true }, published: { desc: true } };

/** Administration > Workflows: the approval flows, their versions, and a JSON editor to publish new ones. */
export function WorkflowsTab({ token, onSessionEnded }: AdminTabProps) {
  const [editing, setEditing] = useState<string | "new" | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  // Paged, searched (name or code) and sorted on the server.
  const list = useServerList((p) => listWorkflows(token, p), COLUMNS, { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;
  const load = list.reload;

  return (
    <section className="panel" aria-label="Workflows">

      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder="Search workflows"
            aria-label="Search workflows" />
        </label>
        <button type="button" className="btn-primary toolbar__action" onClick={() => { setNotice(null); setEditing("new"); }}>
          <PlusIcon />
          New workflow
        </button>
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading workflows…</p>
      ) : list.total === 0 ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col />
              <col style={{ width: "120px" }} />
              <col style={{ width: "110px" }} />
              <col style={{ width: "120px" }} />
              <col style={{ width: "120px" }} />
              <col style={{ width: "180px" }} />
              <col style={{ width: "64px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="Workflow" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="For" sortKey="kind" sort={sort} onSort={toggle} />
                <SortHeader label="Steps" sortKey="steps" sort={sort} onSort={toggle} />
                <SortHeader label="Version" sortKey="version" sort={sort} onSort={toggle} />
                <SortHeader label="Used by" sortKey="used" sort={sort} onSort={toggle} />
                <SortHeader label="Last published" sortKey="published" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((w) => (
                <tr key={w.id}>
                  <td>
                    <div className="item-name">
                      <span className="truncate">{w.name}</span>
                    </div>
                    <span className="muted">{w.code}</span>
                  </td>
                  <td>{w.kind_label}</td>
                  <td>{w.steps.length}</td>
                  <td>{w.latest_version}</td>
                  <td className={w.used_by ? undefined : "muted"}>{w.used_by}</td>
                  <td>{when(w.last_published_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Edit ${w.name}`}
                      onClick={() => { setNotice(null); setEditing(w.id); }}>
                      <EditIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager {...pager} />
        </>
      )}

      <Modal open={editing !== null} size="large" title={editing === "new" ? "New workflow" : "Edit workflow"}
        onClose={() => setEditing(null)}>
        {editing && (
          <WorkflowEditor key={editing} token={token} id={editing === "new" ? null : editing} onCancel={() => setEditing(null)}
            onSessionEnded={onSessionEnded}
            onSaved={(w, created) => {
              setEditing(null);
              setNotice(success(created ? `Created ${w.name}.` : `Published version ${w.latest_version} of ${w.name}.`));
              void load();
            }} />
        )}
      </Modal>
    </section>
  );
}

function WorkflowEditor({ token, id, onCancel, onSaved, onSessionEnded }: {
  token: string;
  id: string | null; // null: a new flow
  onCancel: () => void;
  onSaved: (w: Workflow, created: boolean) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [wf, setWf] = useState<Workflow | null>(null);
  const [types, setTypes] = useState<StepType[]>([]);
  const [text, setText] = useState(id ? "" : JSON.stringify(NEW_FLOW, null, 2));
  // The last checked flow: its steps (and where each goes next), and what it's for (from its step types).
  const [checked, setChecked] = useState<Checked | null>(null);
  // Reset: details, steps and step types are cleared until the flow is checked again.
  const [cleared, setCleared] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fail = useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
      else setError(e instanceof Error ? e.message : "Something went wrong.");
    },
    [onSessionEnded],
  );

  /** Fill the Steps table for a definition just loaded into the editor (a new flow, an older
   *  version), as Check would; quietly: an invalid one just leaves it empty until Check. */
  const showSteps = useCallback(
    (definition: unknown) => {
      setChecked(null);
      setCleared(false);
      checkFlow(token, definition)
        .then((r) => setChecked(checkedOf(definition, r.kind, r.steps)))
        .catch((e) => { if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message); });
    },
    [token, onSessionEnded],
  );

  useEffect(() => {
    listStepTypes(token).then(setTypes).catch(fail);
    if (!id) showSteps(NEW_FLOW);
    if (id)
      getWorkflow(token, id)
        .then((w) => {
          setWf(w);
          setText(JSON.stringify(w.versions[0].definition, null, 2));
          setChecked(checkedOf(w.versions[0].definition, w.kind, w.steps));
        })
        .catch(fail);
  }, [token, id, fail, showSteps]);

  function parsed(): unknown | null {
    try {
      return JSON.parse(text);
    } catch (e) {
      setError(`That isn't valid JSON: ${e instanceof Error ? e.message : ""}`);
      return null;
    }
  }

  async function run(work: (definition: unknown) => Promise<void>) {
    setError(null);
    setNotice(null);
    const definition = parsed();
    if (definition === null) return;
    setBusy(true);
    try {
      await work(definition);
    } catch (e) {
      fail(e);
    } finally {
      setBusy(false);
    }
  }

  const check = () =>
    run(async (definition) => {
      const r = await checkFlow(token, definition);
      setChecked(checkedOf(definition, r.kind, r.steps));
      setCleared(false);
      setNotice(`The flow is valid: ${r.steps.length} steps.`);
    });

  /** Clear the details, steps and step types (the JSON stays) until the flow is checked again. */
  function reset() {
    setChecked(null);
    setCleared(true);
    setError(null);
    setNotice(null);
  }

  const save = () =>
    run(async (definition) => {
      onSaved(id ? await publishWorkflow(token, id, definition) : await createWorkflow(token, definition), !id);
    });

  // "Document": what a kind of flow is for, as the step types name it.
  const kindLabel = (kind: string) => types.find((t) => t.kind === kind)?.kind_label ?? kind;

  // A short fixed list, sorted in the browser (TABLES rule 1); outcomes are a list, so not sortable.
  const { sorted: sortedTypes, sort: typeSort, toggle: toggleTypeSort } = useSort(
    types, { type: { value: (t) => t.code } }, { key: "type", dir: "asc" });
  const { sorted: sortedVersions, sort: versionSort, toggle: toggleVersionSort } = useSort(
    wf?.versions ?? [],
    { version: { value: (v) => v.version, desc: true }, by: { value: (v) => v.published_by ?? "" },
      published: { value: (v) => v.published_at, desc: true } },
    { key: "version", dir: "desc" });

  if (id && !wf) {
    return <div className="modal__body">{error ? <Alert>{error}</Alert> : <p className="admin-message">Loading…</p>}</div>;
  }

  return (
    <>
      <div className="modal__body workflow-editor">
        <Alert onClose={() => setError(null)}>{error}</Alert>
        <Alert tone="success" onClose={() => setNotice(null)}>{notice}</Alert>


        <div className="workflow-editor__grid">
          <div className="workflow-editor__side workflow-editor__json">
            <h3 id="flow-json-title" className="doc-sheet__title">Flow (JSON)</h3>
            <textarea className="flow-json" value={text} spellCheck={false} aria-labelledby="flow-json-title"
              onChange={(e) => { setText(e.target.value); setNotice(null); }} />
          </div>
          <div className="workflow-editor__side workflow-editor__info">
            <h3 className="doc-sheet__title">Details</h3>
            <table className="data-table">
              <colgroup>
                <col style={{ width: "30%" }} />
                <col />
              </colgroup>
              <tbody>
                <tr>
                  <td>Workflow</td>
                  <td className={!cleared && (wf || checked?.name) ? undefined : "muted"}>
                    {cleared ? "—" : checked?.name ? `${checked.name} (${checked.code})` : wf ? `${wf.name} (${wf.code})` : "—"}
                  </td>
                </tr>
                <tr>
                  <td>For</td>
                  <td className={!cleared && (wf || checked) ? undefined : "muted"}>
                    {cleared ? "—" : checked ? kindLabel(checked.kind) : wf ? wf.kind_label : "—"}
                  </td>
                </tr>
              </tbody>
            </table>
            <h3 className="doc-sheet__title">Steps</h3>
            {checked ? <StepsTable steps={checked.steps} on={checked.on} codes /> : <p className="admin-message">Check the flow to see its steps.</p>}
            <h3 className="doc-sheet__title">Step types</h3>
            {cleared ? <p className="admin-message">Check the flow to see the step types.</p> : (
            <table className="data-table data-table--wrap">
              <colgroup>
                <col style={{ width: "46%" }} />
                <col />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Type" sortKey="type" sort={typeSort} onSort={toggleTypeSort} />
                  <th scope="col">Outcomes</th>
                </tr>
              </thead>
              <tbody>
                {sortedTypes.map((t) => (
                  <tr key={t.code}>
                    <td>{t.code}</td>
                    <td>{t.outcomes.join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            )}
            {wf && (
              <>
                <h3 className="doc-sheet__title">Versions</h3>
                <table className="data-table">
                  <colgroup>
                    <col style={{ width: "96px" }} />
                    <col />
                    <col style={{ width: "170px" }} />
                    <col style={{ width: "56px" }} />
                  </colgroup>
                  <thead>
                    <tr>
                      <SortHeader label="Version" sortKey="version" sort={versionSort} onSort={toggleVersionSort} />
                      <SortHeader label="Published by" sortKey="by" sort={versionSort} onSort={toggleVersionSort} />
                      <SortHeader label="Published" sortKey="published" sort={versionSort} onSort={toggleVersionSort} />
                      <th scope="col">
                        <span className="visually-hidden">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {sortedVersions.map((v) => (
                      <tr key={v.version}>
                        <td>{v.version}</td>
                        <td className="truncate">{v.published_by ?? "Built in"}</td>
                        <td>{when(v.published_at)}</td>
                        <td className="row-actions">
                          <button type="button" className="row-btn" aria-label={`Load version ${v.version} into the editor`}
                            onClick={() => { setText(JSON.stringify(v.definition, null, 2)); showSteps(v.definition); setNotice(null); }}>
                            <EyeIcon />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
          </div>
        </div>

      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="btn-secondary" disabled={busy || cleared} onClick={reset}>
          <RestoreIcon />
          Reset
        </button>
        <button type="button" className="btn-secondary" disabled={busy} onClick={() => void check()}>
          <CheckIcon />
          Check
        </button>
        <button type="button" className="btn-primary" disabled={busy} onClick={() => void save()}>
          <PlusIcon />
          {busy ? "Saving…" : wf ? `Publish version ${wf.latest_version + 1}` : "Create"}
        </button>
      </div>
    </>
  );
}
