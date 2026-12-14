import { useCallback, useEffect, useRef, useState } from "react";
import { deleteBusinessDomain, getBusinessDomain, type BusinessDomain } from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { Confirm, success, warn, type Message } from "../../components/common";
import { TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import type { ModulePageProps } from "../../layouts/AppShell";
import { BusinessDomainCreate } from "./BusinessDomainCreate";
import { BusinessDomainDetail } from "./BusinessDomainDetail";
import { BusinessDomainsPanel } from "./BusinessDomainsPanel";

type View = { name: "list" } | { name: "detail"; id: string };

/** Business Domains (Data Product Factory), like Spaces: the list, a new business domain, and one with its data products. */
export function BusinessDomainsPage({ token, onSessionEnded }: ModulePageProps) {
  const [view, setView] = useState<View>({ name: "list" });
  const [refresh, setRefresh] = useState(0); // bumped to load the list again
  const [detail, setDetail] = useState<BusinessDomain | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<BusinessDomain | null>(null);
  const ended = useRef(onSessionEnded);
  ended.current = onSessionEnded;

  const fail = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) ended.current(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  }, []);

  const loadDetail = useCallback(
    (id: string) =>
      getBusinessDomain(token, id)
        .then((d) => { setDetail(d); setError(null); })
        .catch((err) => {
          if (err instanceof ApiError && err.status === 404) {
            setView({ name: "list" });
            setNotice(warn("That business domain no longer exists."));
          } else fail(err);
        }),
    [token, fail],
  );

  useEffect(() => {
    if (view.name === "list") setRefresh((n) => n + 1);
    else void loadDetail(view.id);
  }, [view, loadDetail]);

  function open(id: string) {
    setNotice(null);
    setDetail((d) => (d?.id === id ? d : null));
    setView({ name: "detail", id });
  }

  const page =
    view.name === "detail" ? (
      detail ? (
        <BusinessDomainDetail key={detail.id} token={token} domain={detail} notice={notice} error={error}
          onClearMessage={() => { setNotice(null); setError(null); }}
          onBack={() => { setNotice(null); setView({ name: "list" }); }}
          onChanged={() => void loadDetail(detail.id)}
          onSaved={(d) => { setDetail(d); setNotice(success("Saved.")); }}
          onDelete={() => setDeleting(detail)}
          onSessionEnded={onSessionEnded} />
      ) : (
        <div className="page">
          <p className="admin-message">{error ?? "Loading…"}</p>
        </div>
      )
    ) : (
      <BusinessDomainsPanel token={token} refresh={refresh} onError={fail} error={error} notice={notice}
        onClearNotice={() => setNotice(null)}
        onNew={() => { setNotice(null); setCreating(true); }} onOpen={(d) => open(d.id)} />
    );

  return (
    <>
      {page}
      <Modal open={creating} title="Create business domain" onClose={() => setCreating(false)}>
        {creating && (
          <BusinessDomainCreate token={token} onCancel={() => setCreating(false)} onSessionEnded={onSessionEnded}
            onCreated={(d) => {
              setCreating(false);
              setDetail(d);
              setNotice(success(`Created ${d.name}.`));
              setView({ name: "detail", id: d.id });
            }} />
        )}
      </Modal>
      <Modal open={deleting !== null} title="Delete business domain" onClose={() => setDeleting(null)}>
        {deleting && (
          <Confirm
            message={<>Delete <strong>{deleting.name}</strong>? It disappears for everyone. It's kept on record.</>}
            confirmLabel="Delete"
            busyLabel="Deleting…"
            icon={<TrashIcon />}
            onCancel={() => setDeleting(null)}
            onConfirm={async () => {
              await deleteBusinessDomain(token, deleting.id);
              setDeleting(null);
              setNotice(success(`Deleted ${deleting.name}.`));
              setView({ name: "list" });
            }}
          />
        )}
      </Modal>
    </>
  );
}
