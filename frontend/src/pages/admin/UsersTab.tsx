import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  deactivateUser,
  listUsers,
  reactivateUser,
  upsertUser,
  type AdminUser,
} from "../../api/access";
import { ApiError } from "../../api/http";
import { PlusIcon, UserCheckIcon, UserOffIcon } from "../../components/Icons";
import { FieldError, Form } from "../../components/Form";
import { Modal } from "../../components/Modal";
import { Pager, usePagination } from "../../components/Pager";
import { SortHeader, useSort } from "../../components/Sort";
import type { AdminTabProps } from "../AdminPage";
import { Alert, Confirm, ErrorMessage, Notice, StatusBadge, useErrors, when } from "../../components/common";

type Toggling = { user: AdminUser; to: "deactivate" | "reactivate" } | null;

export function UsersTab({ token, user: me, onAccessChanged, onSessionEnded }: AdminTabProps) {
  const [users, setUsers] = useState<AdminUser[] | null>(null);
  const [adding, setAdding] = useState(false);
  const [toggling, setToggling] = useState<Toggling>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const { error, fail } = useErrors(onSessionEnded);

  const load = useCallback(() => {
    listUsers(token, true).then(setUsers).catch(fail); // everyone, active or not: Status shows which
  }, [token, fail]);
  useEffect(load, [load]);

  const { sorted, sort, toggle } = useSort(
    users ?? [],
    {
      lan_id: { value: (u) => u.lan_id },
      name: { value: (u) => u.display_name },
      department: { value: (u) => u.department },
      title: { value: (u) => u.title },
      email: { value: (u) => u.email },
      status: { value: (u) => u.status },
      last_login: { value: (u) => u.last_login_at, desc: true },
    },
    { key: "lan_id", dir: "asc" },
  );
  const { rows, ...pager } = usePagination(sorted);

  return (
    <section className="panel" aria-labelledby="users-title">
      <div className="panel__head">
        <div>
          <h2 id="users-title" className="panel__title">
            Manage users
          </h2>
        </div>
        <button type="button" className="btn-primary" onClick={() => setAdding(true)}>
          <PlusIcon />
          Add user
        </button>
      </div>

      <Notice onClose={() => setNotice(null)}>{notice}</Notice>

      {error ? (
        <ErrorMessage>{error}</ErrorMessage>
      ) : users === null ? (
        <p className="admin-message">Loading users…</p>
      ) : (
        <>
          <table className="data-table">
            <colgroup>
              <col style={{ width: "11%" }} />
              <col style={{ width: "15%" }} />
              <col style={{ width: "15%" }} />
              <col style={{ width: "15%" }} />
              <col />
              <col style={{ width: "120px" }} />
              <col style={{ width: "170px" }} />
              <col style={{ width: "64px" }} />
            </colgroup>
            <thead>
              <tr>
                <SortHeader label="LAN ID" sortKey="lan_id" sort={sort} onSort={toggle} />
                <SortHeader label="Name" sortKey="name" sort={sort} onSort={toggle} />
                <SortHeader label="Department" sortKey="department" sort={sort} onSort={toggle} />
                <SortHeader label="Title" sortKey="title" sort={sort} onSort={toggle} />
                <SortHeader label="Email" sortKey="email" sort={sort} onSort={toggle} />
                <SortHeader label="Status" sortKey="status" sort={sort} onSort={toggle} />
                <SortHeader label="Last sign-in" sortKey="last_login" sort={sort} onSort={toggle} />
                <th scope="col">
                  <span className="visually-hidden">Actions</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((u) => (
                <tr key={u.lan_id} className={u.status === "INACTIVE" ? "row--inactive" : undefined}>
                  <td className="truncate">{u.lan_id}</td>
                  <td className="truncate">{u.display_name}</td>
                  <td className="truncate">{u.department || <span className="muted">—</span>}</td>
                  <td className="truncate">{u.title || <span className="muted">—</span>}</td>
                  <td className="truncate">{u.email ?? <span className="muted">—</span>}</td>
                  <td>
                    <StatusBadge status={u.status} />
                  </td>
                  <td className="muted">{u.last_login_at ? when(u.last_login_at) : "Never"}</td>
                  <td className="row-actions">
                    {u.lan_id === me.username ? (
                      <button type="button" className="row-btn" disabled aria-label="You can't deactivate yourself">
                        <UserOffIcon />
                      </button>
                    ) : u.status === "ACTIVE" ? (
                      <button type="button" className="row-btn row-btn--danger" aria-label={`Deactivate ${u.display_name}`} onClick={() => setToggling({ user: u, to: "deactivate" })}>
                        <UserOffIcon />
                      </button>
                    ) : (
                      <button type="button" className="row-btn" aria-label={`Reactivate ${u.display_name}`} onClick={() => setToggling({ user: u, to: "reactivate" })}>
                        <UserCheckIcon />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager {...pager} />
        </>
      )}

      <Modal open={adding} title="Add user" onClose={() => setAdding(false)}>
        {adding && (
          <UserForm
            token={token}
            onCancel={() => setAdding(false)}
            onSaved={(u) => {
              setAdding(false);
              setNotice(`Added ${u.display_name} (${u.lan_id}).`);
              load();
            }}
            onSessionEnded={onSessionEnded}
          />
        )}
      </Modal>

      <Modal
        open={toggling !== null}
        title={toggling?.to === "deactivate" ? "Deactivate user" : "Reactivate user"}
        onClose={() => setToggling(null)}
      >
        {toggling && (
          <Confirm
            danger={toggling.to === "deactivate"}
            message={
              toggling.to === "deactivate" ? (
                <>
                  Deactivate <strong>{toggling.user.display_name}</strong> ({toggling.user.lan_id})? They're signed out
                  now and can't sign in again. Their groups and access are kept, but count for nothing until they're
                  reactivated.
                </>
              ) : (
                <>
                  Reactivate <strong>{toggling.user.display_name}</strong> ({toggling.user.lan_id})? They can sign in
                  again, with the groups and access they had.
                </>
              )
            }
            confirmLabel={toggling.to === "deactivate" ? "Deactivate" : "Reactivate"}
            icon={toggling.to === "deactivate" ? <UserOffIcon /> : <UserCheckIcon />}
            busyLabel={toggling.to === "deactivate" ? "Deactivating…" : "Reactivating…"}
            onCancel={() => setToggling(null)}
            onConfirm={async () => {
              const { user, to } = toggling;
              await (to === "deactivate" ? deactivateUser : reactivateUser)(token, user.lan_id);
              setToggling(null);
              setNotice(`${to === "deactivate" ? "Deactivated" : "Reactivated"} ${user.display_name} (${user.lan_id}).`);
              load();
              onAccessChanged();
            }}
          />
        )}
      </Modal>
    </section>
  );
}

// --------------------------------------------------------------------------- add

function UserForm({
  token,
  onCancel,
  onSaved,
  onSessionEnded,
}: {
  token: string;
  onCancel: () => void;
  onSaved: (u: AdminUser) => void;
  onSessionEnded: (message: string) => void;
}) {
  const [form, setForm] = useState({
    lan_id: "",
    display_name: "",
    email: "",
    department: "",
    title: "",
  });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const saved = await upsertUser(token, form.lan_id.trim(), {
        display_name: form.display_name,
        email: form.email.trim() || null,
        department: form.department,
        title: form.title,
      });
      onSaved(saved);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't save the user.");
      setSaving(false);
    }
  }

  return (
    <Form onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-grid">
          <label className="form-field">
            <span>LAN ID</span>
            <input name="lan_id" value={form.lan_id} onChange={set("lan_id")} required autoFocus />
            <FieldError name="lan_id" />
          </label>
          <label className="form-field">
            <span>Name</span>
            <input name="display_name" value={form.display_name} onChange={set("display_name")} required />
            <FieldError name="display_name" />
          </label>
          <label className="form-field">
            <span>Email</span>
            <input name="email" type="email" value={form.email} onChange={set("email")} />
            <FieldError name="email" />
          </label>
          <label className="form-field">
            <span>Department</span>
            <input value={form.department} onChange={set("department")} />
          </label>
          <label className="form-field">
            <span>Title</span>
            <input value={form.title} onChange={set("title")} />
          </label>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn-primary" disabled={saving}>
          <PlusIcon />
          {saving ? "Adding…" : "Add user"}
        </button>
      </div>
    </Form>
  );
}
