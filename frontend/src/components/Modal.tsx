import { useEffect, useRef, type ReactNode } from "react";
import { CloseIcon } from "./Icons";

interface Props {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  /** "large": sized to the screen (most of it), for browsing and picking; the body scrolls inside. */
  size?: "default" | "large";
}

/** Native <dialog>: focus is trapped inside and Escape closes it. */
export function Modal({ open, title, onClose, children, size = "default" }: Props) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      className={size === "large" ? "modal modal--large" : "modal"}
      aria-labelledby="modal-title"
      onCancel={(e) => {
        // Only Escape on the dialog itself: a file input's cancel (its picker closed unused) bubbles up here too.
        if (e.target !== e.currentTarget) return;
        e.preventDefault();
        onClose();
      }}
    >
      <div className="modal__header">
        <h2 id="modal-title" className="modal__title">
          {title}
        </h2>
        <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
          <CloseIcon />
        </button>
      </div>
      {open && children}
    </dialog>
  );
}
