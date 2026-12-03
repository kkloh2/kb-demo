import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../api/http";
import { deleteSpace, getSpace, type SpaceDetail as Detail } from "../../api/spaces";
import { Confirm, success, warn, type Message } from "../../components/common";
import { TrashIcon } from "../../components/Icons";
import { Modal } from "../../components/Modal";
import type { ModulePageProps } from "../../layouts/AppShell";
import "../../styles/spaces.css";
import { SpaceCreate } from "./SpaceCreate";
import { SpaceDetail } from "./SpaceDetail";
import { SpaceList } from "./SpaceList";

type View = { name: "list" } | { name: "detail"; id: string };

/** The Spaces module: the list, a new space, and one space. */
export function SpacesPage({ token, onSessionEnded, onOpenItem }: ModulePageProps) {
  const [view, setView] = useState<View>({ name: "list" });
  const [refresh, setRefresh] = useState(0); // bumped to load the list again
  const [detail, setDetail] = useState<Detail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<Message | null>(null);
  const [creating, setCreating] = useState(false);
  const [deleting, setDeleting] = useState<Detail | null>(null);
  const ended = useRef(onSessionEnded);
  ended.current = onSessionEnded;

  const fail = useCallback((err: unknown) => {
    if (err instanceof ApiError && err.status === 401) ended.current(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  }, []);

  const loadDetail = useCallback(
    (id: string) =>
      getSpace(token, id)
        .then((s) => { setDetail(s); setError(null); })
        .catch((err) => {
          if (err instanceof ApiError && (err.status === 404 || err.status === 403)) {
            setView({ name: "list" });
            setNotice(warn("That space no longer exists, or isn't shared with you any more."));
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
        <SpaceDetail key={detail.id} token={token} space={detail} notice={notice} error={error}
          onClearMessage={() => { setNotice(null); setError(null); }}
          onBack={() => { setNotice(null); setView({ name: "list" }); }}
          onChanged={() => void loadDetail(detail.id)}
          onSaved={(s) => { setDetail(s); setNotice(success("Saved.")); }}
          onDelete={() => setDeleting(detail)}
          onOpenKb={(id) => onOpenItem("KNOWLEDGE_BASES", id)}
          onSessionEnded={onSessionEnded} />
      ) : (
        <div className="page">
          <p className="admin-message">{error ?? "Loading…"}</p>
        </div>
      )
    ) : (
      <SpaceList token={token} refresh={refresh} onError={fail} error={error} notice={notice}
        onClearNotice={() => setNotice(null)} onNew={() => { setNotice(null); setCreating(true); }}
        onOpen={(s) => open(s.id)} />
    );

  return (
    <>
      {page}
      <Modal open={creating} title="Create space" onClose={() => setCreating(false)}>
        {creating && (
          <SpaceCreate token={token} onCancel={() => setCreating(false)} onSessionEnded={onSessionEnded}
            onCreated={(s) => {
              setCreating(false);
              setDetail(s);
              setNotice(success(`Created ${s.name}.`));
              setView({ name: "detail", id: s.id });
            }} />
        )}
      </Modal>
      <Modal open={deleting !== null} title="Delete space" onClose={() => setDeleting(null)}>
        {deleting && (
          <Confirm
            message={<>Delete <strong>{deleting.name}</strong>? It and its documents disappear for everyone. They're kept on record.</>}
            confirmLabel="Delete"
            busyLabel="Deleting…"
            icon={<TrashIcon />}
            onCancel={() => setDeleting(null)}
            onConfirm={async () => {
              await deleteSpace(token, deleting.id);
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
