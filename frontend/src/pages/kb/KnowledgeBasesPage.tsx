import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/http";
import { deleteKb, getKb, syncKb, type Kb, type KbList as KbListData, type KbDetail as KbFull } from "../../api/knowledgeBases";
import { Confirm, info, success, warn, type Message } from "../../components/common";
import { TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import type { ModulePageProps } from "../../layouts/AppShell";
import "../../styles/kb.css";
import { KbCreate } from "./KbCreate";
import { KbDetail } from "./KbDetail";
import { KbList } from "./KbList";

type View = { name: "list" } | { name: "detail"; id: string };

const POLL_MS = 3000;

/** The Knowledge bases module: the list, a new knowledge base, and one knowledge base. */
export function KnowledgeBasesPage({ token, onSessionEnded, openItemId }: ModulePageProps) {
  const [view, setView] = useState<View>(openItemId ? { name: "detail", id: openItemId } : { name: "list" });
  const [list, setList] = useState<KbListData | null>(null); // the latest page the list loaded (for can_create, roots ...)
  const [refresh, setRefresh] = useState(0); // bumped to load the list again
  const [detail, setDetail] = useState<KbFull | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const [deleting, setDeleting] = useState<Kb | null>(null);
  const [creating, setCreating] = useState(false);
  const ended = useRef(onSessionEnded);
  ended.current = onSessionEnded;

  const fail = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) ended.current(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  }, []);

  const loadList = useCallback(() => setRefresh((n) => n + 1), []);
  const loadDetail = useCallback(
    (id: string) =>
      getKb(token, id)
        .then((k) => { setDetail(k); setError(null); })
        .catch((err) => {
          if (err instanceof ApiError && err.status === 404) {
            setView({ name: "list" });
            setNotice(warn("That knowledge base no longer exists."));
          } else fail(err);
        }),
    [token, fail],
  );

  useEffect(() => {
    if (view.name === "list") void loadList();
    if (view.name === "detail") void loadDetail(view.id);
  }, [view, loadList, loadDetail]);

  // While something is syncing, keep the page current.
  const busy =
    view.name === "list"
      ? false // the list polls by itself while something syncs
      : view.name === "detail" && !!detail && (detail.running || detail.sync_status === "SYNCING");
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => {
      if (view.name === "list") void loadList();
      else if (view.name === "detail") void loadDetail(view.id);
    }, POLL_MS);
    return () => clearInterval(t);
  }, [busy, view, loadList, loadDetail]);

  function open(id: string) {
    setNotice(null);
    setDetail((d) => (d?.id === id ? d : null));
    setView({ name: "detail", id });
  }

  async function sync(kb: Kb) {
    try {
      const k = await syncKb(token, kb.id);
      setNotice(info(`Syncing ${kb.name}.`));
      if (view.name === "detail") setDetail(k);
      else void loadList();
    } catch (err) {
      fail(err);
    }
  }

  let page;
  if (view.name === "detail") {
    page = detail ? (
      <KbDetail
        key={detail.id}
        token={token}
        kb={detail}
        isAdmin={!!list?.can_create}
        notice={notice}
        error={error}
        onClearMessage={() => { setNotice(null); setError(null); }}
        onBack={() => { setNotice(null); setView({ name: "list" }); }}
        onSync={() => sync(detail)}
        onDelete={() => setDeleting(detail)}
        onSaved={(k) => { setDetail(k); setNotice(success("Saved.")); }}
        onSessionEnded={onSessionEnded}
      />
    ) : (
      <div className="page">
        <p className="admin-message">{error ?? "Loading…"}</p>
      </div>
    );
  } else {
    page = (
      <KbList
        token={token}
        refresh={refresh}
        onError={fail}
        onLoaded={(l) => { setList(l); setError(null); }}
        error={error}
        notice={notice}
        onClearNotice={() => setNotice(null)}
        onNew={() => { setNotice(null); setCreating(true); }}
        onOpen={(k) => open(k.id)}
      />
    );
  }

  return (
    <>
      {page}
      <Modal open={creating} title="Create knowledge base" size="large" onClose={() => setCreating(false)}>
        {creating && (
          <KbCreate
            token={token}
            mock={!!list?.mock}
            timezone={list?.timezone ?? "Asia/Singapore"}
            stagingRoot={list?.staging_roots[0] ?? ""}
            storageRoot={list?.storage_roots[0] ?? ""}
            onCancel={() => setCreating(false)}
            onCreated={(k) => {
              setCreating(false);
              setDetail(k);
              setNotice(success(`Created ${k.name}.`));
              setView({ name: "detail", id: k.id });
            }}
            onSessionEnded={onSessionEnded}
          />
        )}
      </Modal>
      <Modal open={deleting !== null} title="Delete knowledge base" onClose={() => setDeleting(null)}>
        {deleting && (
          <Confirm
            message={
              <>
                Delete <strong>{deleting.name}</strong>? Its synced copies are removed from Enterprise Data & Knowledge Portal. Nothing changes in
                SharePoint.
              </>
            }
            confirmLabel="Delete"
            busyLabel="Deleting…"
            icon={<TrashIcon />}
            onCancel={() => setDeleting(null)}
            onConfirm={async () => {
              await deleteKb(token, deleting.id);
              setDeleting(null);
              setNotice(success(`Deleted ${deleting.name}.`));
              setView({ name: "list" });
              void loadList();
            }}
          />
        )}
      </Modal>
    </>
  );
}
