import { useState, type FormEvent } from "react";
import {
  changeMember,
  listMembers,
  memberCandidates,
  ROLE_LABEL,
  shareKb,
  unshareKb,
  type Candidate,
  type KbDetail as Kb,
  type Member,
  type MemberRole,
} from "../../api/knowledgeBases";
import { ApiError } from "../../api/http";
import { Alert, Confirm, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { CheckIcon, EditIcon, PlusIcon, SearchIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { Select } from "../../components/Select";
import { SelectAll } from "../../components/SelectAll";
import { SortHeader } from "../../components/Sort";

type Kind = Candidate["type"];
const ROLES: MemberRole[] = ["OWNER", "VIEWER"];
/** Sharing with the EVERYONE group makes the knowledge base public: read-only, so Viewer only. */
const EVERYONE = "EVERYONE";
const ONLY_VIEWER: MemberRole[] = ["VIEWER"];
const MEMBER_COLUMNS = { name: {}, id: {}, role: {}, by: {}, at: { desc: true } };
const keyOf = (c: { type: string; id: string }) => `${c.type}:${c.id}`;

/**
 * Users & Groups: who the knowledge base is shared with, laid out like a space's Users & Groups.
 * Owners and platform administrators see it (the tab is theirs only), add users or groups (several
 * at once, all or none), change their role and remove them. There's always an owner, so the last
 * owner can't be changed or removed.
 */
export function UsersTab({ token, kb, onSessionEnded }: {
  token: string;
  kb: Kb;
  onSessionEnded: (m: string) => void;
}) {
  const [kind, setKind] = useState<Kind>("USER");
  const [role, setRole] = useState("");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Member | null>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  // Paged, searched and filtered on the server; `owners` counts every owner (the last one is kept).
  const list = useServerList((p) => listMembers(token, kb.id, p, role, kind), MEMBER_COLUMNS, { key: "name", dir: "asc" },
    fail, { role, kind });
  const users = kind === "USER";
  const what = users ? "users" : "groups";
  const { rows, sort, toggle, pager } = list;
  const owners = list.data?.owners ?? 0;
  const lastOwner = (m: Member) => m.role === "OWNER" && owners <= 1;

  return (
    <section className="panel" aria-label="Users & Groups">
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="tabs" role="tablist" aria-label="Users or groups">
        {(["USER", "GROUP"] as Kind[]).map((k) => (
          <button key={k} type="button" role="tab" id={`kb-members-tab-${k}`} aria-selected={kind === k}
            aria-controls="kb-members-panel" className="tab" onClick={() => { setKind(k); list.setQuery(""); }}>
            {k === "USER" ? "Users" : "Groups"}
          </button>
        ))}
      </div>

      <div role="tabpanel" id="kb-members-panel" aria-labelledby={`kb-members-tab-${kind}`}>
        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder={`Search ${what}`}
              aria-label={`Search ${what}`} />
          </label>
          <label className="filter">
            <span className="visually-hidden">Role</span>
            <Select value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="">All roles</option>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </Select>
          </label>
          <button type="button" className="btn-primary toolbar__action" onClick={() => { setNotice(null); setAdding(true); }}>
            <PlusIcon />
            {users ? "Add users" : "Add groups"}
          </button>
        </div>

        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">{`Loading ${what}…`}</p>
        ) : list.total === 0 ? (
          <p className="admin-message">{list.searching || role ? "Nothing matches." : `No ${what} added yet.`}</p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                {users && <col style={{ width: "160px" }} />}
                <col style={{ width: "220px" }} />
                <col style={{ width: "150px" }} />
                <col style={{ width: "170px" }} />
                <col style={{ width: "88px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  {users && <SortHeader label="LAN ID" sortKey="id" sort={sort} onSort={toggle} />}
                  <SortHeader label="Role" sortKey="role" sort={sort} onSort={toggle} />
                  <SortHeader label="Added by" sortKey="by" sort={sort} onSort={toggle} />
                  <SortHeader label="Added" sortKey="at" sort={sort} onSort={toggle} />
                  <th scope="col">
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={m.id}>
                    <td className="truncate">{m.principal_name}</td>
                    {users && <td className="truncate">{m.principal}</td>}
                    <td>
                      <span className="pill pill--muted">{ROLE_LABEL[m.role]}</span>
                    </td>
                    <td className={m.granted_by ? "truncate" : "muted"}>{m.granted_by ?? "—"}</td>
                    <td>{when(m.granted_at)}</td>
                    <td className="row-actions">
                      <button type="button" className="row-btn" aria-label={`Change the role of ${m.principal_name}`}
                        disabled={lastOwner(m)} onClick={() => setEditing(m)}>
                        <EditIcon />
                      </button>
                      <button type="button" className="row-btn row-btn--danger" aria-label={`Remove ${m.principal_name}`}
                        disabled={lastOwner(m)} onClick={() => setRemoving(m)}>
                        <TrashIcon />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
      </div>

      <Modal open={adding} size="large" title={users ? "Add users" : "Add groups"} onClose={() => setAdding(false)}>
        {adding && (
          <AddDialog token={token} kb={kb} kind={kind} onCancel={() => setAdding(false)} onSessionEnded={onSessionEnded}
            onAdded={(people, r) => {
              setAdding(false);
              list.reload();
              const n = people.length;
              const who = n === 1 ? people[0].name : `${n} ${users ? "users" : "groups"}`;
              setNotice(success(`Added ${who} as ${ROLE_LABEL[r].toLowerCase()}.`));
            }} />
        )}
      </Modal>

      <Modal open={editing !== null} title="Change role" onClose={() => setEditing(null)}>
        {editing && (
          <RoleDialog member={editing} onCancel={() => setEditing(null)}
            onSave={async (r) => {
              const m = await changeMember(token, kb.id, editing.id, r);
              setEditing(null);
              list.reload();
              setNotice(success(`${m.principal_name} is now ${ROLE_LABEL[m.role].toLowerCase()}.`));
            }} />
        )}
      </Modal>

      <Modal open={removing !== null} title="Remove user or group" onClose={() => setRemoving(null)}>
        {removing && (
          <Confirm
            message={`Remove ${removing.principal_name} from this knowledge base? They lose access straight away.`}
            confirmLabel="Remove"
            busyLabel="Removing…"
            icon={<TrashIcon />}
            onCancel={() => setRemoving(null)}
            onConfirm={async () => {
              await unshareKb(token, kb.id, removing.id);
              list.reload();
              setNotice(success(`Removed ${removing.principal_name}.`));
              setRemoving(null);
            }}
          />
        )}
      </Modal>
    </section>
  );
}

/** Role choice: one of Owner or Viewer. Roles outside `allowed` can't be picked (Everyone is only a viewer). */
function RolePick({ value, onChange, allowed = ROLES }: {
  value: MemberRole;
  onChange: (role: MemberRole) => void;
  allowed?: MemberRole[];
}) {
  return (
    <fieldset className="form-field picks">
      <legend>Role</legend>
      <div className="picks__list">
        {ROLES.map((r) => (
          <label key={r} className="pick">
            <input type="radio" name="role" checked={value === r} disabled={!allowed.includes(r)} onChange={() => onChange(r)} />
            <span>{ROLE_LABEL[r]}</span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

/** Pick users, or groups (the sub-tab you're on), from a paged list ticked on the right; choose their
 *  role; add them: all or none. Ticks are kept across pages. */
function AddDialog({ token, kb, kind, onCancel, onAdded, onSessionEnded }: {
  token: string;
  kb: Kb;
  kind: Kind;
  onCancel: () => void;
  onAdded: (people: Candidate[], role: MemberRole) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [chosen, setChosen] = useState<Map<string, Candidate>>(new Map());
  const [role, setRole] = useState<MemberRole>("VIEWER");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const everyone = [...chosen.values()].some((c) => c.type === "GROUP" && c.id === EVERYONE);

  const pick = (next: Map<string, Candidate>) => {
    setChosen(next);
    if ([...next.values()].some((c) => c.type === "GROUP" && c.id === EVERYONE)) setRole("VIEWER");
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const people = [...chosen.values()];
      await shareKb(token, kb.id, people, role);
      onAdded(people, role);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't add them.");
      setBusy(false);
    }
  }

  return (
    <form noValidate onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <CandidateTable kind={kind} token={token} kb={kb} chosen={chosen} onPick={pick} onSessionEnded={onSessionEnded} />
        <RolePick value={role} onChange={setRole} allowed={everyone ? ONLY_VIEWER : ROLES} />
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy || chosen.size === 0}>
          <PlusIcon />
          {busy ? "Adding…" : "Add"}
        </button>
      </div>
    </form>
  );
}

const USER_COLUMNS = { name: {}, id: {}, detail: {} };
const GROUP_COLUMNS = { name: {} };

/** The Add pop-up's list: users (Name, LAN ID, Department) or groups (Name). */
function CandidateTable({ kind, token, kb, chosen, onPick, onSessionEnded }: {
  kind: Kind;
  token: string;
  kb: Kb;
  chosen: Map<string, Candidate>;
  onPick: (next: Map<string, Candidate>) => void;
  onSessionEnded: (m: string) => void;
}) {
  const users = kind === "USER";
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList<Candidate, string>((p) => memberCandidates(token, kb.id, p, kind),
    users ? USER_COLUMNS : GROUP_COLUMNS, { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;
  const onPage = rows.filter((c) => chosen.has(keyOf(c))).length;
  const what = users ? "users" : "groups";

  const tick = (c: Candidate) => {
    const next = new Map(chosen);
    if (next.has(keyOf(c))) next.delete(keyOf(c));
    else next.set(keyOf(c), c);
    onPick(next);
  };
  const tickPage = (on: boolean) => {
    const next = new Map(chosen);
    for (const c of rows) {
      if (on) next.set(keyOf(c), c);
      else next.delete(keyOf(c));
    }
    onPick(next);
  };

  return (
    <>
      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} autoFocus onChange={(e) => list.setQuery(e.target.value)}
            placeholder={`Search ${what}`} aria-label={`Search ${what}`} />
        </label>
      </div>
      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">{`Loading ${what}…`}</p>
      ) : list.total === 0 ? (
        <p className="admin-message">
          {list.searching
            ? "Nothing matches."
            : users
              ? "No one to add. People need to sign in to Enterprise Data & Knowledge Portal once before they can be added."
              : "No groups to add."}
        </p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col />
              {users && <col style={{ width: "180px" }} />}
              {users && <col style={{ width: "240px" }} />}
              <col style={{ width: "48px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                {users && <SortHeader label="LAN ID" sortKey="id" sort={sort} onSort={toggle} />}
                {users && <SortHeader label="Department" sortKey="detail" sort={sort} onSort={toggle} />}
                <th scope="col">
                  <SelectAll total={rows.length} chosen={onPage} onChange={tickPage} />
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((c) => (
                <tr key={keyOf(c)} className={chosen.has(keyOf(c)) ? "row--selected" : undefined}>
                  <td className="truncate">{c.name}</td>
                  {users && <td className="truncate">{c.id}</td>}
                  {users && <td className="truncate">{c.detail || "—"}</td>}
                  <td>
                    <input type="checkbox" className="row-check" aria-label={`Select ${c.name}`}
                      checked={chosen.has(keyOf(c))} onChange={() => tick(c)} />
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

function RoleDialog({ member, onCancel, onSave }: {
  member: Member;
  onCancel: () => void;
  onSave: (role: MemberRole) => Promise<void>;
}) {
  const [role, setRole] = useState<MemberRole>(member.role);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onSave(role);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't change the role.");
      setBusy(false);
    }
  }

  return (
    <form noValidate onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-stack">
          <label className="form-field">
            <span>{member.principal_type === "USER" ? "User" : "Group"}</span>
            <input value={member.principal_name} readOnly />
          </label>
          <RolePick value={role} onChange={setRole}
            allowed={member.principal_type === "GROUP" && member.principal === EVERYONE ? ONLY_VIEWER : ROLES} />
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy || role === member.role}>
          <CheckIcon />
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </form>
  );
}
