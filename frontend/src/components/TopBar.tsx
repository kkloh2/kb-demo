import { useEffect, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import type { User } from "../api/auth";
import { SearchIcon } from "./Icons";
import { Modal } from "./Modal";
import type { NavItem } from "./Sidebar";
import { UserMenu } from "./UserMenu";

/** A page anyone can go to from the top bar's search: its section and icon, for the list. */
interface Target {
  key: string;
  label: string;
  section: string;
  icon: ReactNode;
}

const isMac = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform);

/** The bar over every page: where you are (section / page), a search that jumps to any page (also ⌘K or
 *  Ctrl+K), and the account menu. */
export function TopBar({ user, items, active, onNavigate, onSignOut }: {
  user: User;
  items: NavItem[];
  active: string | null;
  onNavigate: (key: string) => void;
  onSignOut: () => void;
}) {
  const [searching, setSearching] = useState(false);
  const targets = useMemo<Target[]>(() => items.flatMap((i) =>
    i.children ? i.children.map((c) => ({ key: c.key, label: c.label, section: i.label, icon: c.icon }))
      : [{ key: i.key, label: i.label, section: "", icon: i.icon }]), [items]);
  const here = targets.find((t) => t.key === active);

  useEffect(() => {
    function onKey(e: globalThis.KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setSearching(true);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <header className="topbar">
      <ol className="crumbs" aria-label="You are here">
        {here?.section && <li>{here.section}</li>}
        {here && <li aria-current="page">{here.label}</li>}
      </ol>
      <button type="button" className="topbar__search" onClick={() => setSearching(true)} aria-keyshortcuts={isMac ? "Meta+K" : "Control+K"}>
        <SearchIcon />
        Go to a page…
        <span className="kbd" aria-hidden="true">{isMac ? "⌘K" : "Ctrl K"}</span>
      </button>
      <UserMenu user={user} onSignOut={onSignOut} />
      <Modal open={searching} title="Go to" onClose={() => setSearching(false)}>
        {searching && (
          <GoTo targets={targets} onGo={(key) => { setSearching(false); onNavigate(key); }} />
        )}
      </Modal>
    </header>
  );
}

/** Type to narrow the pages down; arrows and Enter (or a click) go to one. */
function GoTo({ targets, onGo }: { targets: Target[]; onGo: (key: string) => void }) {
  const [q, setQ] = useState("");
  const [at, setAt] = useState(0);
  const s = q.trim().toLowerCase();
  const found = targets.filter((t) => !s || t.label.toLowerCase().includes(s) || t.section.toLowerCase().includes(s));
  const pick = Math.min(at, Math.max(found.length - 1, 0));

  function onKey(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown") { e.preventDefault(); setAt(Math.min(pick + 1, found.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setAt(Math.max(pick - 1, 0)); }
    else if (e.key === "Enter" && found[pick]) { e.preventDefault(); onGo(found[pick].key); }
  }

  return (
    <div className="goto">
      <label className="goto__input">
        <SearchIcon />
        <input autoFocus value={q} placeholder="Type a page name" aria-label="Page name" role="combobox"
          aria-expanded="true" aria-controls="goto-list" aria-activedescendant={found[pick] ? `goto-${found[pick].key}` : undefined}
          onChange={(e) => { setQ(e.target.value); setAt(0); }} onKeyDown={onKey} />
      </label>
      {found.length === 0 ? (
        <p className="goto__empty">Nothing matches.</p>
      ) : (
        <ul id="goto-list" className="goto__list" role="listbox" aria-label="Pages">
          {found.map((t, i) => (
            <li key={t.key} role="option" id={`goto-${t.key}`} aria-selected={i === pick}>
              <button type="button" className="goto__item" data-on={i === pick || undefined} tabIndex={-1}
                onMouseEnter={() => setAt(i)} onClick={() => onGo(t.key)}>
                {t.icon}
                {t.label}
                <span className="goto__section">{t.section}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
