import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { myAccess, type Module, type MyAccess } from "../api/access";
import type { User } from "../api/auth";
import { ApiError } from "../api/http";
import { ApprovalsIcon, BookIcon, DocCheckIcon, ModuleIcon, SettingsIcon, ShieldIcon, SpacesIcon } from "../components/Icons";
import { Sidebar, type NavItem } from "../components/Sidebar";
import { AdminPage } from "../pages/AdminPage";
import { ApprovalsPage } from "../pages/approvals/ApprovalsPage";
import { DocCheckerPage } from "../pages/doc-checker/DocCheckerPage";
import { SpacesPage } from "../pages/spaces/SpacesPage";
import { KnowledgeBasesPage } from "../pages/kb/KnowledgeBasesPage";
import { NoAccessPage } from "../pages/NoAccessPage";
import "../styles/shell.css";

const COLLAPSED_KEY = "dh.sidebarCollapsed";

/** Icons the server may name for a module (source_system.icon). */
const ICONS: Record<string, ReactNode> = {
  settings: <SettingsIcon />,
  book: <BookIcon />,
  "doc-check": <DocCheckIcon />,
  spaces: <SpacesIcon />,
  approvals: <ApprovalsIcon />,
};

/** Modules listed together under one heading in the navigation panel (only the heading has an icon).
 *  The group sits where its first module would; modules the person can't open are left out, and a
 *  group with none is left out. */
const NAV_GROUPS = [
  { key: "KNOWLEDGE_PRODUCT_FACTORY", label: "Knowledge Product Factory", icon: <BookIcon />,
    codes: ["SPACES", "KNOWLEDGE_BASES", "DOC_CHECKER"] },
  { key: "GOVERNANCE", label: "Governance", icon: <ShieldIcon />, codes: ["ADMINISTRATION", "APPROVALS"] },
];

function navItems(modules: Module[]): NavItem[] {
  const out: NavItem[] = [];
  for (const m of modules) {
    const group = NAV_GROUPS.find((g) => g.codes.includes(m.code));
    if (!group) {
      out.push({ key: m.code, label: m.name, icon: ICONS[m.icon] ?? <ModuleIcon /> });
    } else if (!out.some((i) => i.key === group.key)) {
      const children = group.codes.flatMap((code) => {
        const c = modules.find((x) => x.code === code);
        return c ? [{ key: c.code, label: c.name }] : [];
      });
      out.push({ key: group.key, label: group.label, icon: group.icon, children });
    }
  }
  return out;
}

export interface ModulePageProps {
  token: string;
  user: User;
  access: MyAccess;
  module: Module;
  /** Reload the caller's access, e.g. after an administrator changed their own grants. */
  onAccessChanged: () => void;
  onSessionEnded: (message: string) => void;
  /** Go to another module and open one of its items there (e.g. a space's knowledge base). */
  onOpenItem: (moduleCode: string, itemId: string) => void;
  /** The item another module asked this one to open, if any. */
  openItemId?: string;
}

/** The page for each module code. A new module adds its page here. */
const PAGES: Record<string, (p: ModulePageProps) => ReactNode> = {
  ADMINISTRATION: (p) => <AdminPage {...p} />,
  KNOWLEDGE_BASES: (p) => <KnowledgeBasesPage {...p} />,
  DOC_CHECKER: (p) => <DocCheckerPage {...p} />,
  SPACES: (p) => <SpacesPage {...p} />,
  APPROVALS: (p) => <ApprovalsPage {...p} />,
};

function readCollapsed(): boolean {
  try {
    return localStorage.getItem(COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}

interface Props {
  token: string;
  user: User;
  onSignOut: () => void;
  /** The session ended while in use (e.g. the user was deactivated): back to sign-in with this message. */
  onSessionEnded: (message: string) => void;
}

/** The signed-in app: the modules the person can open on the left, the current one on the right. */
export function AppShell({ token, user, onSignOut, onSessionEnded }: Props) {
  const [access, setAccess] = useState<MyAccess | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [opening, setOpening] = useState<{ code: string; id: string; n: number } | null>(null);
  const [collapsed, setCollapsed] = useState(readCollapsed);
  const sessionEnded = useRef(onSessionEnded); // a new function each render mustn't reload access
  sessionEnded.current = onSessionEnded;

  const load = useCallback(() => {
    myAccess(token)
      .then((a) => {
        setAccess(a);
        setError(null);
        // Keep the current module if it's still there; otherwise open the first one.
        setActive((cur) => (cur && a.modules.some((m) => m.code === cur) ? cur : (a.modules[0]?.code ?? null)));
      })
      .catch((err) => {
        if (err instanceof ApiError && err.status === 401) sessionEnded.current(err.message);
        else setError(err instanceof Error ? err.message : "Couldn't load your access.");
      });
  }, [token]);
  useEffect(load, [load]);

  function toggle() {
    setCollapsed((c) => {
      try {
        localStorage.setItem(COLLAPSED_KEY, c ? "0" : "1");
      } catch {
        /* preference just won't be remembered */
      }
      return !c;
    });
  }

  const items = navItems(access?.modules ?? []);
  const module = access?.modules.find((m) => m.code === active);

  let page: ReactNode = null;
  if (error) {
    page = (
      <div className="page">
        <p className="page__lede">{error}</p>
      </div>
    );
  } else if (access && !module) {
    page = <NoAccessPage user={user} />;
  } else if (access && module) {
    const render = PAGES[module.code];
    page = render ? (
      <Fragment key={`${module.code}:${opening?.n ?? 0}`}>
        {render({
          token, user, access, module, onAccessChanged: load, onSessionEnded,
          onOpenItem: (code, id) => { setOpening((o) => ({ code, id, n: (o?.n ?? 0) + 1 })); setActive(code); },
          openItemId: opening?.code === module.code ? opening.id : undefined,
        })}
      </Fragment>
    ) : (
      <div className="page">
        <div className="page-head">
          <h1 className="page__title">{module.name}</h1>
        </div>
        <p className="page__lede">This module isn't available in Enterprise Data & Knowledge Portal's web app yet.</p>
      </div>
    );
  }

  return (
    <div className="shell">
      <Sidebar
        user={user}
        items={items}
        active={active}
        collapsed={collapsed}
        onToggle={toggle}
        onNavigate={(code) => { setOpening(null); setActive(code); }}
        onSignOut={onSignOut}
      />
      <main className="shell__main">{page}</main>
    </div>
  );
}
