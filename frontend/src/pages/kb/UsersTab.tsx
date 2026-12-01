import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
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
import { AlertIcon, CheckIcon, EditIcon, SearchIcon, TrashIcon, UsersIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import { Pager, usePagination } from "../../components/Pager";
import { Select } from "../../components/Select";
import { SortHeader, useSort } from "../../components/Sort";

const TYPE_LABEL = { USER: "User", GROUP: "Group" } as const;
const ROLES: MemberRole[] = ["OWNER", "VIEWER"];

/**
 * Users: who the knowledge base is shared with. Everyone with access sees the list; owners and
 * platform administrators share it with users and groups, change roles and stop sharing. There is
 * always at least one owner, so the last owner's actions are disabled.
 */
export function UsersTab({ token, kb, canManage, onSessionEnded }: {
  token: string;
  kb: Kb;
  canManage: boolean;
  onSessionEnded: (m: string) => void;
}) {
  const [members, setMembers] = useState<Member[] | null>(null);
  const [query, setQuery] = useState("");
  const [role, setRole] = useState("");
  const [sharing, setSharing] = useState(false);
  const [editing, setEditing] = useState<Member | null>(null);
  const [removing, setRemoving] = useState<Member | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  const load = useCallback(() => listMembers(token, kb.id).then(setMembers).catch(fail), [token, kb.id, fail]);
  useEffect(() => {
    void load();
  }, [load]);

  const owners = (members ?? []).filter((m) => m.role === "OWNER").length;
  const filtered = useMemo(() => {
    const qy = query.trim().toLowerCase();
    return (members ?? []).filter(
      (m) => (!qy || m.principal_name.toLowerCase().includes(qy) || m.principal.toLowerCase().includes(qy)) &&
        (!role || m.role === role),
    );
  }, [members, query, role]);
  const { sorted, sort, toggle } = useSort(
    filtered,
    {
      name: { value: (m) => m.principal_name },
      id: { value: (m) => m.principal },
      type: { value: (m) => TYPE_LABEL[m.principal_type] },
      role: { value: (m) => ROLE_LABEL[m.role] },
      by: { value: (m) => m.granted_by },
      at: { value: (m) => m.granted_at, desc: true },
    },
    { key: "name", dir: "asc" },
  );
  const { rows, ...pager } = usePagination(sorted);
  const lastOwner = (m: Member) => m.role === "OWNER" && owners <= 1;

  return (
    <section className="panel" aria-labelledby="kb-users-title">
      <div className="panel__head">
        <h2 id="kb-users-title" className="panel__title">
          Users{members ? ` (${members.length})` : ""}
        </h2>
        {canManage && (
          <button type="button" className="btn-primary" onClick={() => setSharing(true)}>
            <UsersIcon />
            Share
          </button>
        )}
      </div>

      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>

      <div className="toolbar">
        <label className="search">
          <SearchIcon />
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search users and groups"
            aria-label="Search users and groups" />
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
      </div>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : members === null ? (
        <p className="admin-message">Loading users…</p>
      ) : filtered.length === 0 ? (
        <p className="admin-message">Nothing matches.</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col />
              <col style={{ width: "160px" }} />
              <col style={{ width: "100px" }} />
              <col style={{ width: "110px" }} />
              <col style={{ width: "140px" }} />
              <col style={{ width: "190px" }} />
              <col style={{ width: "96px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="LAN ID / code" sortKey="id" sort={sort} onSort={toggle} />
                <SortHeader label="Type" sortKey="type" sort={sort} onSort={toggle} />
                <SortHeader label="Role" sortKey="role" sort={sort} onSort={toggle} />
                <SortHeader label="Shared by" sortKey="by" sort={sort} onSort={toggle} />
                <SortHeader label="Shared" sortKey="at" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((m) => (
                <tr key={m.id}>
                  <td className="truncate">{m.principal_name}</td>
                  <td className="truncate muted">{m.principal}</td>
                  <td>{TYPE_LABEL[m.principal_type]}</td>
                  <td>{ROLE_LABEL[m.role]}</td>
                  <td className={m.granted_by ? undefined : "muted"}>{m.granted_by ?? "—"}</td>
                  <td>{when(m.granted_at)}</td>
                  <td className="row-actions">
                    <button type="button" className="row-btn" aria-label={`Change the role of ${m.principal_name}`}
                      disabled={!canManage || lastOwner(m)} onClick={() => setEditing(m)}>
                      <EditIcon />
                    </button>
                    <button type="button" className="row-btn row-btn--danger" aria-label={`Stop sharing with ${m.principal_name}`}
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

      <Modal open={sharing} title="Share knowledge base" onClose={() => setSharing(false)}>
        <ShareDialog token={token} kb={kb} onCancel={() => setSharing(false)} onSessionEnded={onSessionEnded}
          onShared={async (m) => {
            setSharing(false);
            setNotice(success(`Shared with ${m.principal_name} as ${ROLE_LABEL[m.role].toLowerCase()}.`));
            await load();
          }} />
      </Modal>

      <Modal open={editing !== null} title="Change role" onClose={() => setEditing(null)}>
        {editing && (
          <RoleDialog member={editing} onCancel={() => setEditing(null)}
            onSave={async (r) => {
              const m = await changeMember(token, kb.id, editing.id, r);
              setEditing(null);
              setNotice(success(`${m.principal_name} is now ${ROLE_LABEL[m.role].toLowerCase()}.`));
              await load();
            }} />
        )}
      </Modal>

      <Modal open={removing !== null} title="Stop sharing" onClose={() => setRemoving(null)}>
        {removing && (
          <Confirm
            message={`Stop sharing this knowledge base with ${removing.principal_name}? They lose access straight away.`}
            confirmLabel="Stop sharing"
            busyLabel="Removing…"
            icon={<TrashIcon />}
            onCancel={() => setRemoving(null)}
            onConfirm={async () => {
              await unshareKb(token, kb.id, removing.id);
              setNotice(success(`Stopped sharing with ${removing.principal_name}.`));
              setRemoving(null);
              await load();
            }}
          />
        )}
      </Modal>
    </section>
  );
}

/** Find a user or group (as you type), pick one, choose the role. */
function ShareDialog({ token, kb, onCancel, onShared, onSessionEnded }: {
  token: string;
  kb: Kb;
  onCancel: () => void;
  onShared: (m: Member) => Promise<void>;
  onSessionEnded: (m: string) => void;
}) {
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Candidate[] | null>(null);
  const [picked, setPicked] = useState<Candidate | null>(null);
  const [role, setRole] = useState<MemberRole>("VIEWER");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    const id = window.setTimeout(() => {
      memberCandidates(token, kb.id, query)
        .then((c) => live && setFound(c))
        .catch((e) => {
          if (!live) return;
          if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
          else setError(e instanceof Error ? e.message : "Couldn't search.");
        });
    }, 250);
    return () => {
      live = false;
      window.clearTimeout(id);
    };
  }, [token, kb.id, query, onSessionEnded]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!picked) {
      setFieldError("Choose a user or a group.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onShared(await shareKb(token, kb.id, picked, role));
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't share the knowledge base.");
      setBusy(false);
    }
  }

  return (
    <form noValidate onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-stack">
          <div className="form-field">
            <span>User or group</span>
            <label className="search">
              <SearchIcon />
              <input type="search" value={query} autoFocus placeholder="Search by name, LAN ID or group"
                aria-label="Search by name, LAN ID or group" onChange={(e) => { setQuery(e.target.value); setFieldError(null); }} />
            </label>
            {fieldError && (
              <span className="field-error" role="alert">
                <AlertIcon />
                {fieldError}
              </span>
            )}
          </div>
          {found === null ? (
            <p className="admin-message">Searching…</p>
          ) : found.length === 0 ? (
            <p className="admin-message">No one found. People need to sign in to Data Hub once before they can be added.</p>
          ) : (
            <table className="data-table data-table--compact">
              <colgroup>
                <col style={{ width: "40px" }} />
                <col />
                <col style={{ width: "150px" }} />
                <col style={{ width: "80px" }} />
                <col style={{ width: "160px" }} />
              </colgroup>
              <thead>
                <tr>
                  <th scope="col">
                    <span className="visually-hidden">Chosen</span>
                  </th>
                  <th scope="col">Name</th>
                  <th scope="col">LAN ID / code</th>
                  <th scope="col">Type</th>
                  <th scope="col">Department / size</th>
                </tr>
              </thead>
              <tbody>
                {found.map((c) => {
                  const chosen = picked?.type === c.type && picked.id === c.id;
                  return (
                    <tr key={`${c.type}:${c.id}`} tabIndex={0} aria-label={`Choose ${c.name}`}
                      className={`row--link${chosen ? " row--selected" : ""}`}
                      onClick={() => { setPicked(c); setFieldError(null); }}
                      onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), setPicked(c), setFieldError(null))}>
                      <td className="pick-mark">{chosen && <CheckIcon />}</td>
                      <td className="truncate">{c.name}</td>
                      <td className="truncate muted">{c.id}</td>
                      <td>{TYPE_LABEL[c.type]}</td>
                      <td className="truncate muted">{c.detail || "—"}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          <label className="form-field">
            <span>Role</span>
            <Select value={role} onChange={(e) => setRole(e.target.value as MemberRole)}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </Select>
          </label>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={busy}>
          <UsersIcon />
          {busy ? "Sharing…" : picked ? `Share with ${picked.name}` : "Share"}
        </button>
      </div>
    </form>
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
            <span>{member.principal_name}</span>
            <Select value={role} onChange={(e) => setRole(e.target.value as MemberRole)}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </Select>
          </label>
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
