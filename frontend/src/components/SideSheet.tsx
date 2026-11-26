import { useEffect, type ReactNode } from "react";
import { CloseIcon } from "./Icons";

/**
 * A panel that slides in from the right, full height, beside the page (see PAGES in tokens.css):
 * for looking at one thing (a file) while the list stays usable. Not a pop-up: no backdrop, the
 * page isn't blocked, and opening another row just changes what it shows. Esc or × closes it.
 */
export function SideSheet({ title, icon, actions, onClose, children }: {
  title: string;
  icon?: ReactNode;
  actions?: ReactNode;
  onClose: () => void;
  children: ReactNode;
}) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && !e.defaultPrevented && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);

  return (
    <aside className="side-sheet" role="complementary" aria-labelledby="side-sheet-title">
      <header className="side-sheet__head">
        {icon && <span className="side-sheet__icon" aria-hidden="true">{icon}</span>}
        <h2 id="side-sheet-title" className="side-sheet__title">
          {title}
        </h2>
        <div className="side-sheet__actions">
          {actions}
          <button type="button" className="icon-btn" aria-label="Close" onClick={onClose}>
            <CloseIcon />
          </button>
        </div>
      </header>
      <div className="side-sheet__body">{children}</div>
    </aside>
  );
}
