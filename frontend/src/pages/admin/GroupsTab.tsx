import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  addMembers,
  getGroup,
  groupCandidates,
  listGroups,
  removeMember,
  type Group,
  type GroupDetail,
  type Member,
  type MemberCandidate,
} from "../../api/access";
import { ApiError } from "../../api/http";
import { Alert, Confirm, ErrorMessage, StatusBadge, success, useErrors, when, type Message } from "../../components/common";
import { EditIcon, PlusIcon, SearchIcon, TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager } from "../../components/Pager";
import { SelectAll } from "../../components/SelectAll";
import { useServerList } from "../../components/ServerList";
import { SortHeader } from "../../components/Sort";
import type { AdminTabProps } from "../AdminPage";
import "../../styles/spaces.css";

// Built-in groups (Everyone, Admin) first by default, then by name.
const COLUMNS = { kind: {}, name: {}, code: {} };

/**
 * Groups: Everyone (every active user), Admin (administrators of every system) and the managed
 * groups. Edit one to see its members and add or remove them: administrators manage Admin's
 * members, and the owners of a managed group (or an administrator) its members. Everyone can't be
 * edited, and Admin always keeps an active member.
 */
export function GroupsTab({ token, user: me, onAccessChanged, onSessionEnded }: AdminTabProps) {
  const [editing, setEditing] = useState<Group | null>(null);
  const { error, fail } = useErrors(onSessionEnded);
  const list = useServerList((p) => listGroups(token, p), COLUMNS, { key: "kind", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;

  return (
    <section className="panel" aria-label="Groups">

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={list.query} onChange={(e) => list.setQuery(e.target.value)} placeholder="Search by name or code"
            aria-label="Search by name or code" />
        </label>
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : list.data === null ? (
        <p className="admin-message">Loading groups…</p>
      ) : list.total === 0 ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col style={{ width: "40%" }} />
              <col />
              <col style={{ width: "64px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="Group" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Code" sortKey="code" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((g) => (
                <tr key={g.code}>
                  <td className="truncate">{g.name}</td>
                  <td className="truncate muted">{g.code}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Edit the members of ${g.name}`}
                      disabled={g.kind === "EVERYONE" || !g.can_manage} onClick={() => setEditing(g)}>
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

      <Modal open={editing !== null} size="large" title={editing?.name ?? ""} onClose={() => setEditing(null)}>
        {editing && (
          <GroupDialog key={editing.code} token={token} group={editing} me={me.username} onClose={() => setEditing(null)}
            onChanged={(removedMe) => { list.reload(); if (removedMe) onAccessChanged(); }} onSessionEnded={onSessionEnded} />
        )}
      </Modal>
    </section>
  );
}

/** One group's members, in the Edit pop-up: add users (like a space's Add users) or remove them. */
function GroupDialog({ token, group, me, onClose, onChanged, onSessionEnded }: {
  token: string;
  group: Group;
  me: string;
  onClose: () => void;
  onChanged: (removedMe: boolean) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [detail, setDetail] = useState<GroupDetail | null>(null);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  const load = useCallback(() => getGroup(token, group.code).then(setDetail).catch(fail), [token, group.code, fail]);
  useEffect(() => {
    void load();
  }, [load]);

  const canManage = !!detail?.can_manage;
  const activeMembers = detail?.members.filter((m) => m.status === "ACTIVE").length ?? 0;
  // Admin keeps an active member; a managed group keeps an owner.
  const keeps = (m: Member) =>
    group.kind === "ADMINS" ? m.status === "ACTIVE" && activeMembers <= 1
      : m.is_owner && (detail?.members.filter((x) => x.is_owner).length ?? 0) <= 1;

  return (
    <>
      <div className="modal__body">
        <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>
        <div className="toolbar">
          <button type="button" className="btn-primary toolbar__action" disabled={!canManage}
            onClick={() => { setNotice(null); setAdding(true); }}>
            <PlusIcon />
            Add users
          </button>
        </div>
        {error ? (
          <ErrorMessage>{error}</ErrorMessage>
        ) : !detail ? (
          <p className="admin-message">Loading members…</p>
        ) : detail.members.length === 0 ? (
          <p className="admin-message">No members yet.</p>
        ) : (
          <table className="data-table">
            <colgroup>
              <col />
              <col style={{ width: "20%" }} />
              {group.kind === "MANAGED" && <col style={{ width: "120px" }} />}
              <col style={{ width: "110px" }} />
              <col style={{ width: "170px" }} />
              <col style={{ width: "56px" }} />
            </colgroup>
            <thead>
              <tr>
                <th scope="col">Name</th>
                <th scope="col">LAN ID</th>
                {group.kind === "MANAGED" && <th scope="col">Membership</th>}
                <th scope="col">Status</th>
                <th scope="col">Added</th>
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {detail.members.map((m) => (
                <tr key={m.lan_id} className={m.status === "INACTIVE" ? "row--inactive" : undefined}>
                  <td className="truncate">{m.display_name}</td>
                  <td className="truncate muted">{m.lan_id}</td>
                  {group.kind === "MANAGED" && <td>{m.is_owner ? "Owner" : "Member"}</td>}
                  <td>
                    <StatusBadge status={m.status} />
                  </td>
                  <td>{when(m.added_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn row-btn--danger" aria-label={`Remove ${m.display_name}`}
                      disabled={!canManage || keeps(m)} onClick={() => setRemoving(m)}>
                      <TrashIcon />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onClose}>
          Close
        </button>
      </div>

      <Modal open={adding} size="large" title="Add users" onClose={() => setAdding(false)}>
        {adding && (
          <AddUsersDialog token={token} group={group} onCancel={() => setAdding(false)} onSessionEnded={onSessionEnded}
            onAdded={(n) => {
              setAdding(false);
              void load();
              onChanged(false);
              setNotice(success(`Added ${n} ${n === 1 ? "user" : "users"}.`));
            }} />
        )}
      </Modal>

      <Modal open={removing !== null} title="Remove member" onClose={() => setRemoving(null)}>
        {removing && (
          <Confirm
            message={group.kind === "ADMINS"
              ? `Remove ${removing.display_name} from ${group.name}? They stop being an administrator of every system straight away.`
              : `Remove ${removing.display_name} from ${group.name}? They lose what the group gives them straight away.`}
            confirmLabel="Remove"
            busyLabel="Removing…"
            icon={<TrashIcon />}
            onCancel={() => setRemoving(null)}
            onConfirm={async () => {
              await removeMember(token, group.code, removing.lan_id);
              setRemoving(null);
              void load();
              onChanged(removing.lan_id === me);
              setNotice(success(`Removed ${removing.display_name}.`));
            }}
          />
        )}
      </Modal>
    </>
  );
}

const CANDIDATE_COLUMNS = { name: {}, id: {}, detail: {} };

/** Pick users from a paged, searchable list ticked on the right (ticks kept across pages); add them
 *  all, or none if one can't be added. Laid out like a space's Add users. */
function AddUsersDialog({ token, group, onCancel, onAdded, onSessionEnded }: {
  token: string;
  group: Group;
  onCancel: () => void;
  onAdded: (count: number) => void;
  onSessionEnded: (m: string) => void;
}) {
  const [chosen, setChosen] = useState<Map<string, MemberCandidate>>(new Map());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { error: listError, fail } = useErrors(onSessionEnded);
  const list = useServerList<MemberCandidate, string>((p) => groupCandidates(token, group.code, p), CANDIDATE_COLUMNS,
    { key: "name", dir: "asc" }, fail);
  const { rows, sort, toggle, pager } = list;
  const onPage = rows.filter((c) => chosen.has(c.lan_id)).length;

  const tick = (c: MemberCandidate) => {
    const next = new Map(chosen);
    if (next.has(c.lan_id)) next.delete(c.lan_id);
    else next.set(c.lan_id, c);
    setChosen(next);
  };
  const tickPage = (on: boolean) => {
    const next = new Map(chosen);
    for (const c of rows) {
      if (on) next.set(c.lan_id, c);
      else next.delete(c.lan_id);
    }
    setChosen(next);
  };

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await addMembers(token, group.code, [...chosen.keys()]);
      onAdded(chosen.size);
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
        <div className="toolbar">
          <label className="search">
            <SearchIcon />
            <input type="search" value={list.query} autoFocus onChange={(e) => list.setQuery(e.target.value)}
              placeholder="Search users" aria-label="Search users" />
          </label>
        </div>
        {listError ? (
          <ErrorMessage>{listError}</ErrorMessage>
        ) : list.data === null ? (
          <p className="admin-message">Loading users…</p>
        ) : list.total === 0 ? (
          <p className="admin-message">
            {list.searching
              ? "Nothing matches."
              : "No one to add. People need to sign in to Enterprise Data & Knowledge Portal once before they can be added."}
          </p>
        ) : (
          <>
            <table className="data-table">
              <colgroup>
                <col />
                <col style={{ width: "180px" }} />
                <col style={{ width: "240px" }} />
                <col style={{ width: "48px" }} />
              </colgroup>
              <thead>
                <tr>
                  <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                  <SortHeader label="LAN ID" sortKey="id" sort={sort} onSort={toggle} />
                  <SortHeader label="Department" sortKey="detail" sort={sort} onSort={toggle} />
                  <th scope="col">
                    <SelectAll total={rows.length} chosen={onPage} onChange={tickPage} />
                  </th>
                </tr>
              </thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.lan_id} className={chosen.has(c.lan_id) ? "row--selected" : undefined}>
                    <td className="truncate">{c.display_name}</td>
                    <td className="truncate">{c.lan_id}</td>
                    <td className="truncate">{c.department || "—"}</td>
                    <td>
                      <input type="checkbox" className="row-check" aria-label={`Select ${c.display_name}`}
                        checked={chosen.has(c.lan_id)} onChange={() => tick(c)} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager {...pager} />
          </>
        )}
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
