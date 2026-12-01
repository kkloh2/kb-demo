import { useEffect, useState } from "react";
import { ApiError } from "../../api/http";
import { Alert } from "../../components/common";
import { DownloadIcon, FileIcon } from "../../components/Icons";
import { SideSheet } from "../../components/SideSheet";

/** What the browser can show by itself in the viewer. */
export const VIEWABLE = /\.(pdf|png|jpe?g|gif|webp|txt)$/i;

/**
 * A file in the side sheet (PAGES rule 6): fetched with the session's token and shown by the
 * browser's own viewer, with a download button. Used for synced files and approval evidence.
 * `load` is called once per file (the owner gives the sheet a `key` per file).
 */
export function FileViewer({ name, load, onClose, onSessionEnded }: {
  name: string;
  load: () => Promise<Blob>;
  onClose: () => void;
  onSessionEnded: (m: string) => void;
}) {
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    let made: string | null = null;
    load()
      .then((blob) => {
        if (!live) return;
        made = URL.createObjectURL(blob);
        setUrl(made);
      })
      .catch((e) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) onSessionEnded(e.message);
        else setError(e instanceof Error ? e.message : "Couldn't open the file.");
      });
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
    // `load` is a new function each render: the sheet is keyed per file, so loading once is right.
  }, [onSessionEnded]);

  function download() {
    if (!url) return;
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    a.click();
  }

  return (
    <SideSheet title={name} icon={<FileIcon />} onClose={onClose}
      actions={
        <button type="button" className="icon-btn" aria-label={`Download ${name}`} disabled={!url} onClick={download}>
          <DownloadIcon />
        </button>
      }>
      {error ? (
        <div className="side-sheet__message">
          <Alert>{error}</Alert>
        </div>
      ) : !url ? (
        <p className="admin-message">Loading…</p>
      ) : (
        <iframe className="side-sheet__frame" src={url} title={name} />
      )}
    </SideSheet>
  );
}
