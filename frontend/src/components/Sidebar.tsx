import { useState, type ReactNode } from "react";
import type { User } from "../api/auth";
import { ChevronIcon, PanelIcon } from "./Icons";
import { UserMenu } from "./UserMenu";

/** A module in the navigation panel (from GET /api/me/access), or a group of modules: a group has
 *  the icon, its modules are listed under it without one. */
export interface NavItem {
  key: string;
  label: string;
  icon?: ReactNode;
  children?: NavItem[];
}

interface Props {
  user: User;
  items: NavItem[];
  active: string | null;
  collapsed: boolean;
  onToggle: () => void;
  onNavigate: (key: string) => void;
  onSignOut: () => void;
}

export function Sidebar({ user, items, active, collapsed, onToggle, onNavigate, onSignOut }: Props) {
  return (
    <aside className={`sidebar${collapsed ? " sidebar--collapsed" : ""}`}>
      <div className="sidebar__brand">
        {collapsed ? (
          // Collapsed: the logo doubles as the expand button (shows the
          // expand icon on hover/focus).
          <button
            type="button"
            className="brand-toggle"
            onClick={onToggle}
            aria-label="Expand navigation"
          >
            <img src="/ocbc-symbol.svg" alt="" />
            <PanelIcon expand />
          </button>
        ) : (
          <>
            <img src="/ocbc-symbol.svg" alt="" />
            <span className="sidebar__product">Enterprise Data & Knowledge Portal</span>
            <button
              type="button"
              className="icon-btn sidebar__collapse"
              onClick={onToggle}
              aria-label="Collapse navigation"
            >
              <PanelIcon />
            </button>
          </>
        )}
      </div>

      <nav className="sidebar__nav" aria-label="Main">
        <ul className="nav-list">
          {items.map((item) =>
            item.children ? (
              <NavGroup key={item.key} group={item} active={active} collapsed={collapsed}
                onExpandSidebar={onToggle} onNavigate={onNavigate} />
            ) : (
              <li key={item.key}>
                <NavButton item={item} current={item.key === active} onClick={() => onNavigate(item.key)} />
              </li>
            ),
          )}
        </ul>
      </nav>

      <div className="sidebar__user">
        <UserMenu user={user} collapsed={collapsed} onSignOut={onSignOut} />
      </div>
    </aside>
  );
}

function NavButton({ item, current, onClick }: { item: NavItem; current: boolean; onClick: () => void }) {
  return (
    <button type="button" className={`nav-item${item.icon ? "" : " nav-item--child"}`}
      aria-current={current ? "page" : undefined} onClick={onClick}>
      {item.icon}
      <span className="nav-item__label">{item.label}</span>
    </button>
  );
}

/** A group heading (icon, label, chevron) that shows or hides its modules. In the collapsed panel only
 *  its icon shows; clicking it opens the panel with the group's modules showing. */
function NavGroup({ group, active, collapsed, onExpandSidebar, onNavigate }: {
  group: NavItem;
  active: string | null;
  collapsed: boolean;
  onExpandSidebar: () => void;
  onNavigate: (key: string) => void;
}) {
  const [open, setOpen] = useState(true);
  const children = group.children ?? [];
  const holdsActive = children.some((c) => c.key === active);
  const listId = `nav-group-${group.key}`;
  const shown = open && !collapsed;
  return (
    <li>
      <button type="button" className={`nav-item nav-item--group${holdsActive && !shown ? " nav-item--holds-current" : ""}`}
        aria-expanded={shown} aria-controls={listId}
        onClick={() => {
          if (collapsed) {
            setOpen(true);
            onExpandSidebar();
          } else setOpen((o) => !o);
        }}>
        {group.icon}
        <span className="nav-item__label">{group.label}</span>
        <span className="nav-item__chevron" data-open={shown || undefined}>
          <ChevronIcon dir="down" />
        </span>
      </button>
      <ul id={listId} className="nav-list nav-list--sub" hidden={!shown}>
        {children.map((c) => (
          <li key={c.key}>
            <NavButton item={c} current={c.key === active} onClick={() => onNavigate(c.key)} />
          </li>
        ))}
      </ul>
    </li>
  );
}
