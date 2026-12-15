import type { ReactNode } from "react";
import { PanelIcon } from "./Icons";

/** A page in the navigation panel, or a section of pages: a section's heading has no link of its own;
 *  every page has its icon. */
export interface NavItem {
  key: string;
  label: string;
  icon?: ReactNode;
  children?: NavItem[];
}

interface Props {
  items: NavItem[];
  active: string | null;
  collapsed: boolean;
  onToggle: () => void;
  onNavigate: (key: string) => void;
}

/** The navigation panel: the product, then each section's pages (heading, then its pages with their icons).
 *  Collapsed, it is a rail of the pages' icons, their labels kept for screen readers. The account menu is in
 *  the top bar. */
export function Sidebar({ items, active, collapsed, onToggle, onNavigate }: Props) {
  return (
    <aside className={`sidebar${collapsed ? " sidebar--collapsed" : ""}`}>
      <div className="sidebar__brand">
        {collapsed ? (
          // Collapsed: the logo doubles as the expand button (shows the expand icon on hover/focus).
          <button type="button" className="brand-toggle" onClick={onToggle} aria-label="Expand navigation">
            <img src="/ocbc-symbol.svg" alt="" />
            <PanelIcon expand />
          </button>
        ) : (
          <>
            <img src="/ocbc-symbol.svg" alt="" />
            <span className="sidebar__product">Lumen One</span>
            <button type="button" className="icon-btn sidebar__collapse" onClick={onToggle} aria-label="Collapse navigation">
              <PanelIcon />
            </button>
          </>
        )}
      </div>

      <nav className="sidebar__nav" aria-label="Main">
        {items.map((item) =>
          item.children ? (
            <section key={item.key} className="nav-section" aria-labelledby={`nav-${item.key}`}>
              <h2 id={`nav-${item.key}`} className="nav-section__title">{item.label}</h2>
              <ul className="nav-list">
                {item.children.map((c) => (
                  <li key={c.key}>
                    <NavButton item={c} current={c.key === active} onClick={() => onNavigate(c.key)} />
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <ul key={item.key} className="nav-list">
              <li>
                <NavButton item={item} current={item.key === active} onClick={() => onNavigate(item.key)} />
              </li>
            </ul>
          ),
        )}
      </nav>
    </aside>
  );
}

function NavButton({ item, current, onClick }: { item: NavItem; current: boolean; onClick: () => void }) {
  return (
    <button type="button" className="nav-item" aria-current={current ? "page" : undefined} onClick={onClick}>
      {item.icon}
      <span className="nav-item__label">{item.label}</span>
    </button>
  );
}
