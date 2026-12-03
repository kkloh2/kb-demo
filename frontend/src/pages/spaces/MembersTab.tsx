import { useState, type FormEvent } from "react";
import { ApiError } from "../../api/http";
import {
  listSpaceMembers,
  addSpaceMembers,
  setSpaceRoles,
  spaceCandidates,
  SPACE_ROLE_LABEL,
  SPACE_ROLES,
  type Candidate,
  type SpaceDetail,
  type SpaceMember,
  type SpaceRole,
} from "../../api/spaces";
import { Alert, Confirm, ErrorMessage, success, useErrors, when, type Message } from "../../components/common";
import { AlertIcon, CheckIcon, EditIcon, PlusIcon, SearchIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { useServerList } from "../../components/ServerList";
import { Select } from "../../components/Select";
import { SelectAll } from "../../components/SelectAll";
import { SortHeader } from "../../components/Sort";

type Kind = Candidate["type"];
const roleList = (roles: SpaceRole[]) => roles.map((r) => SPACE_ROLE_LABEL[r].toLowerCase()).join(", ");
const MEMBER_COLUMNS = { name: {}, id: {}, type: {}, roles: {}, by: {}, at: { desc: true } };
const keyOf = (c: { type: string; id: string }) => `${c.type}:${c.id}`;
/** Adding the EVERYONE group makes the space public: read-only, so Viewer only. */
const EVERYONE = "EVERYONE";
const ONLY_VIEWER: SpaceRole[] = ["VIEWER"];

/**
 * Users: the users and groups added to the space, and their roles (one person or group may hold
 * several, e.g. Maker and Checker). Everyone with access sees the list; owners and platform
 * administrators add users and groups (several at once), change roles and remove them. There's always an owner, so the last owner can't be
 * removed and keeps the Owner role.
 */
export function MembersTab({ token, space, onChanged, onSessionEnded }: {
  token: string;
  space: SpaceDetail;
  onChanged: () => void; // users changed: reload the space (your own roles may have changed)
  onSessionEnded: (m: string) => void;
}) {
  const canManage = space.access.manage;
  const [kind, setKind] = useState<Kind>("USER");
  const [role, setRole] = useState("");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<SpaceMember | null>(null);
  const [removing, setRemoving] = useState<SpaceMember | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  // Paged, searched and filtered on the server; `owners` counts every owner (the last one is kept).
  const list = useServerList((p) => listSpaceMembers(token, space.id, p, role, kind), MEMBER_COLUMNS, { key: "name", dir: "asc" },
    fail, { role, kind });
  const users = kind === "USER";
  const what = users ? "users" : "groups";
  const { rows, sort, toggle, pager } = list;
  const owners = list.data?.owners ?? 0;
  const lastOwner = (m: SpaceMember) => m.roles.includes("OWNER") && owners <= 1;

  return (
    <section className="panel" aria-label="Users & Groups">
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="tabs" role="tablist" aria-label="Users or groups">
        {(["USER", "GROUP"] as Kind[]).map((k) => (
          <button key={k} type="button" role="tab" id={`members-tab-${k}`} aria-selected={kind === k}
            aria-controls="members-panel" className="tab" onClick={() => { setKind(k); list.setQuery(""); }}>
            {k === "USER" ? "Users" : "Groups"}
          </button>
        ))}
      </div>

      <div role="tabpanel" id="members-panel" aria-labelledby={`members-tab-${kind}`}>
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
              {SPACE_ROLES.map((r) => (
                <option key={r} value={r}>
                  {SPACE_ROLE_LABEL[r]}
                </option>
              ))}
            </Select>
          </label>
          {canManage && (
            <button type="button" className="btn-primary toolbar__action" onClick={() => { setNotice(null); setAdding(true); }}>
              <PlusIcon />
              {users ? "Add users" : "Add groups"}
            </button>
          )}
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
                  <SortHeader label="Roles" sortKey="roles" sort={sort} onSort={toggle} />
                  <SortHeader label="Added by" sortKey="by" sort={sort} onSort={toggle} />
                  <SortHeader label="Added" sortKey="at" sort={sort} onSort={toggle} />
                  <th scope="col">
                    <span className="visually-hidden">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={`${m.principal_type}:${m.principal}`}>
                    <td className="truncate">{m.principal_name}</td>
                    {users && <td className="truncate">{m.principal}</td>}
                    <td>
                      <span className="member-roles">
                        {m.roles.map((r) => (
                          <span key={r} className="pill pill--muted">{SPACE_ROLE_LABEL[r]}</span>
                        ))}
                      </span>
                    </td>
                    <td className={m.granted_by ? "truncate" : "muted"}>{m.granted_by ?? "—"}</td>
                    <td>{when(m.granted_at)}</td>
                    <td className="row-actions">
                      <button type="button" className="row-btn" aria-label={`Change the roles of ${m.principal_name}`}
                        disabled={!canManage} onClick={() => setEditing(m)}>
                        <EditIcon />
                      </button>
                      <button type="button" className="row-btn row-btn--danger" aria-label={`Remove ${m.principal_name}`}
                        disabled={!canManage || lastOwner(m)} onClick={() => setRemoving(m)}>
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
          <AddDialog token={token} space={space} kind={kind} onCancel={() => setAdding(false)} onSessionEnded={onSessionEnded}
            onAdded={(people, roles) => {
              setAdding(false);
              list.reload();
              onChanged();
              const count = (type: Candidate["type"], one: string, many: string) => {
                const n = people.filter((c) => c.type === type).length;
                return n ? `${n} ${n === 1 ? one : many}` : "";
              };
              const who = people.length === 1
                ? people[0].name
                : [count("USER", "user", "users"), count("GROUP", "group", "groups")].filter(Boolean).join(" and ");
              setNotice(success(`Added ${who} as ${roleList(roles)}.`));
            }} />
        )}
      </Modal>

      <Modal open={editing !== null} title="Change roles" onClose={() => setEditing(null)}>
        {editing && (
          <RolesDialog member={editing} lastOwner={lastOwner(editing)} onCancel={() => setEditing(null)}
            onSave={async (roles) => {
              await setSpaceRoles(token, space.id, { type: editing.principal_type, id: editing.principal }, roles);
              setEditing(null);
              list.reload();
              onChanged();
              setNotice(success(`${editing.principal_name} is now ${roleList(roles)}.`));
            }} />
        )}
      </Modal>

      <Modal open={removing !== null} title="Remove user or group" onClose={() => setRemoving(null)}>
        {removing && (
          <Confirm
            message={`Remove ${removing.principal_name} from this space? They lose access straight away.`}
            confirmLabel="Remove"
            busyLabel="Removing…"
            icon={<TrashIcon />}
            onCancel={() => setRemoving(null)}
            onConfirm={async () => {
              await setSpaceRoles(token, space.id, { type: removing.principal_type, id: removing.principal }, []);
              list.reload();
              onChanged();
              setNotice(success(`Removed ${removing.principal_name}.`));
              setRemoving(null);
            }}
          />
        )}
      </Modal>
    </section>
  );
}

/** Role chips: tick as many as apply. `locked` roles can't be unticked (the last owner's Owner);
 *  roles outside `allowed` can't be ticked (Everyone is only a viewer). */
function RolePicks({ value, onChange, locked = [], allowed, error }: {
  value: SpaceRole[];
  onChange: (roles: SpaceRole[]) => void;
  locked?: SpaceRole[];
  allowed?: SpaceRole[];
  error?: string | null;
}) {
  const toggle = (r: SpaceRole) =>
    onChange(value.includes(r) ? value.filter((x) => x !== r) : SPACE_ROLES.filter((x) => x === r || value.includes(x)));
  return (
    <fieldset className="form-field picks">
      <legend>Roles</legend>
      <div className="picks__list">
        {SPACE_ROLES.map((r) => (
          <label key={r} className="pick">
            <input type="checkbox" name="roles" checked={value.includes(r)}
              disabled={locked.includes(r) || (allowed !== undefined && !allowed.includes(r))}
              onChange={() => toggle(r)} />
            <span>{SPACE_ROLE_LABEL[r]}</span>
          </label>
        ))}
      </div>
      {error && (
        <span className="field-error" role="alert">
          <AlertIcon />
          {error}
        </span>
      )}
    </fieldset>
  );
}

/** Pick users, or groups (the Users & Groups sub-tab you're on), from a paged list ticked on the right;
 *  tick their roles; add them: all or none. Ticks are kept across pages. */
function AddDialog({ token, space, kind, onCancel, onAdded, onSessionEnded }: {
  token: string;
  space: SpaceDetail;
  kind: Kind;
  onCancel: () => void;
  onAdded: (people: Candidate[], roles: SpaceRole[]) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [chosen, setChosen] = useState<Map<string, Candidate>>(new Map());
  const [roles, setRoles] = useState<SpaceRole[]>(["VIEWER"]);
  const [rolesError, setRolesError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const everyone = [...chosen.values()].some((c) => c.type === "GROUP" && c.id === EVERYONE);

  const pick = (next: Map<string, Candidate>) => {
    setChosen(next);
    if ([...next.values()].some((c) => c.type === "GROUP" && c.id === EVERYONE)) setRoles(ONLY_VIEWER);
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!roles.length) {
      setRolesError("Choose at least one role.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const people = [...chosen.values()];
      await addSpaceMembers(token, space.id, people, roles);
      onAdded(people, roles);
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
        <CandidateTable kind={kind} token={token} space={space} chosen={chosen} onPick={pick}
          onSessionEnded={onSessionEnded} />
        <RolePicks value={roles} error={rolesError} onChange={(r) => { setRoles(r); setRolesError(null); }}
          allowed={everyone ? ONLY_VIEWER : undefined} />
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

/** One tab of the Add pop-up: users (Name, LAN ID, Department) or groups (Name). */
function CandidateTable({ kind, token, space, chosen, onPick, onSessionEnded }: {
  kind: Kind;
  token: string;
  space: SpaceDetail;
  chosen: Map<string, Candidate>;
  onPick: (next: Map<string, Candidate>) => void;
  onSessionEnded: (m: string) => void;
}) {
  const users = kind === "USER";
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList<Candidate, string>((p) => spaceCandidates(token, space.id, p, kind),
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

function RolesDialog({ member, lastOwner, onCancel, onSave }: {
  member: SpaceMember;
  lastOwner: boolean;
  onCancel: () => void;
  onSave: (roles: SpaceRole[]) => Promise<void>;
}) {
  const [roles, setRoles] = useState<SpaceRole[]>(member.roles);
  const [rolesError, setRolesError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const changed = roles.join() !== member.roles.join();

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!roles.length) {
      setRolesError("Choose at least one role. To take away their access, remove them instead.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onSave(roles);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't change the roles.");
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
          <RolePicks value={roles} locked={lastOwner ? ["OWNER"] : []} error={rolesError}
            allowed={member.principal_type === "GROUP" && member.principal === EVERYONE ? ONLY_VIEWER : undefined}
            onChange={(r) => { setRoles(r); setRolesError(null); }} />
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy || !changed}>
          <CheckIcon />
          {busy ? "Saving…" : "Save"}
        </button>
      </div>
    </form>
  );
}
