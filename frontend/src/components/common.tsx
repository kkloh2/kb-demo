import { useCallback, useEffect, useState, type ReactNode } from "react";
import { ApiError } from "../api/http";
import { AlertIcon, CheckIcon, CloseIcon, InfoIcon } from "./Icons";

/** Error state for a tab: a 401 ends the session (back to sign-in); anything else is shown. */
export function useErrors(onSessionEnded: (message: string) => void) {
  const [error, setError] = useState<string | null>(null);
  const fail = useCallback(
    (err: unknown, fallback = "Something went wrong.") => {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : fallback);
    },
    [onSessionEnded],
  );
  return { error, setError, fail };
}

/** "25 Nov 2026, 16:05" in the viewer's time zone; "—" when missing. */
export function when(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export type AlertTone = "error" | "warn" | "info" | "success";

/** A page-level message and its tone ("Syncing …" is info, "Saved." is success). */
export interface Message {
  tone: AlertTone;
  text: string;
}

export const info = (text: string): Message => ({ tone: "info", text });
export const success = (text: string): Message => ({ tone: "success", text });
export const warn = (text: string): Message => ({ tone: "warn", text });

const ALERT_ICON: Record<AlertTone, ReactNode> = {
  error: <AlertIcon />,
  warn: <AlertIcon />,
  info: <InfoIcon />,
  success: <CheckIcon />,
};

/**
 * A banner (see ALERTS in tokens.css): red for an error that stopped an action, amber for a
 * warning, grey for information, green when something worked. Renders nothing without children.
 * Every banner has a × to clear it; a new message shows again. `onClose` lets the owner forget it too.
 * `attempt`: a counter the owner bumps on every try (e.g. each Sign in click), so the same message
 * shows again for a new attempt even after it was cleared.
 */
export function Alert({ tone = "error", children, onClose, attempt }: {
  tone?: AlertTone;
  children: ReactNode;
  onClose?: () => void;
  attempt?: number;
}) {
  const [cleared, setCleared] = useState(false);
  useEffect(() => setCleared(false), [children, attempt]); // a new message, or a new attempt, is shown again
  if (!children || cleared) return null;
  return (
    <div className={`alert alert--${tone}`} role={tone === "error" ? "alert" : "status"}>
      {ALERT_ICON[tone]}
      <span className="alert__text">{children}</span>
      <button type="button" className="alert__close" aria-label="Clear message"
        onClick={() => { setCleared(true); onClose?.(); }}>
        <CloseIcon />
      </button>
    </div>
  );
}

/** Something worked (green banner). */
export function Notice({ children, onClose }: { children: ReactNode; onClose?: () => void }) {
  return <Alert tone="success" onClose={onClose}>{children}</Alert>;
}

/** A page or panel couldn't load (red banner). */
export function ErrorMessage({ children, onClose }: { children: ReactNode; onClose?: () => void }) {
  return <Alert onClose={onClose}>{children}</Alert>;
}

export function StatusBadge({ status }: { status: string }) {
  return status === "ACTIVE" ? (
    <span className="status status--active">Active</span>
  ) : (
    <span className="status status--inactive">Inactive</span>
  );
}

/** A modal body asking to confirm an action that is hard to undo. */
export function Confirm({
  message,
  confirmLabel,
  cancelLabel = "Cancel",
  busyLabel = "Working…",
  icon,
  danger = true,
  onConfirm,
  onCancel,
}: {
  message: ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  busyLabel?: string;
  /** The confirm button's icon (see the button standard in tokens.css). */
  icon: ReactNode;
  danger?: boolean;
  onConfirm: () => Promise<void>;
  onCancel: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function confirm() {
    setError(null);
    setBusy(true);
    try {
      await onConfirm();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Something went wrong.");
      setBusy(false);
    }
  }

  return (
    <>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <p className="modal__text">{message}</p>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          {cancelLabel}
        </button>
        <button type="button" className={danger ? "btn-danger" : "btn-primary"} onClick={confirm} disabled={busy}>
          {icon}
          {busy ? busyLabel : confirmLabel}
        </button>
      </div>
    </>
  );
}
