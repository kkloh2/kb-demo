import { Fragment, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { myAccess, type Module, type MyAccess } from "../api/access";
import type { User } from "../api/auth";
import { ApiError } from "../api/http";
import {
  ApprovalsIcon, BookIcon, BookmarkIcon, DatabaseIcon, DocCheckIcon, FlowIcon, GlobeIcon, GridIcon, HistoryIcon, KeyIcon,
  LibraryIcon, ModuleIcon, SettingsIcon, ShieldIcon, SpacesIcon, StoreIcon, TrendIcon, UserIcon, UsersIcon,
} from "../components/Icons";
import { Sidebar, type NavItem } from "../components/Sidebar";
import { TopBar } from "../components/TopBar";
import { AdminSectionPage, ADMIN_SECTIONS, adminSections } from "../pages/AdminPage";
import { ApprovalsPage } from "../pages/approvals/ApprovalsPage";
import { DocCheckerPage } from "../pages/doc-checker/DocCheckerPage";
import { BusinessDomainsPage } from "../pages/dp/BusinessDomainsPage";
import { MonitoringPage } from "../pages/dp/MonitoringPage";
import { DataProductCatalogPage, KnowledgeProductCatalogPage } from "../pages/marketplace/CatalogPages";
import { MySubscriptionsPage } from "../pages/marketplace/MySubscriptionsPage";
import { ProductDashboardPage } from "../pages/dp/ProductDashboardPage";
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
  database: <DatabaseIcon />,
  store: <StoreIcon />,
};

/** Modules listed together under one heading in the navigation panel (only the heading has an icon).
 *  The group sits where its first module would; modules the person can't open are left out, and a
 *  group with none is left out. */
const NAV_GROUPS = [
  { key: "KNOWLEDGE_PRODUCT_FACTORY", label: "Knowledge Product Factory", icon: <BookIcon />,
    codes: ["SPACES", "KNOWLEDGE_BASES", "DOC_CHECKER"] },
  { key: "DATA_PRODUCT_FACTORY", label: "Data Product Factory", icon: <DatabaseIcon />, codes: ["DATA_PRODUCTS"] },
  { key: "MARKETPLACE_GROUP", label: "Marketplace", icon: <StoreIcon />, codes: ["MARKETPLACE"] },
  { key: "GOVERNANCE", label: "Governance", icon: <ShieldIcon />, codes: ["ADMINISTRATION", "APPROVALS"] },
];

type Page = { key: string; label: string };

/** More pages a module shows in the navigation, before and after its own (the module's access opens them all). */
const EXTRA_PAGES: Record<string, { before?: Page[]; after?: Page[] }> = {
  DATA_PRODUCTS: {
    before: [{ key: "BUSINESS_DOMAINS", label: "Business Domains" }],
    after: [{ key: "PRODUCT_MONITORING", label: "Product Monitoring" }],
  },
};

/** Modules shown only as their pages, with no page of their own. */
const ONLY_PAGES: Record<string, Page[]> = {
  MARKETPLACE: [
    { key: "DATA_PRODUCT_CATALOG", label: "Data Product Catalog" },
    { key: "KNOWLEDGE_PRODUCT_CATALOG", label: "Knowledge Product Catalog" },
    { key: "MY_SUBSCRIPTIONS", label: "My Subscriptions" },
  ],
};

/** A module's pages in the navigation: its own and its EXTRA_PAGES; Administration instead shows each of
 *  its sections the person may open (Users, Groups, ...), and the Marketplace its catalogs (ONLY_PAGES). */
function modulePages(m: Module, access: MyAccess | null): Page[] {
  if (m.code === "ADMINISTRATION") return access ? adminSections(access, m).map(({ key, label }) => ({ key, label })) : [];
  if (ONLY_PAGES[m.code]) return ONLY_PAGES[m.code];
  return [...(EXTRA_PAGES[m.code]?.before ?? []), { key: m.code, label: m.name }, ...(EXTRA_PAGES[m.code]?.after ?? [])];
}

/** The module a navigation page belongs to (a module's code counts as its own, even when not shown). */
const moduleOf = (modules: Module[], access: MyAccess | null, key: string | null) =>
  key ? modules.find((m) => m.code === key || modulePages(m, access).some((p) => p.key === key)) : undefined;

/** The page a module opens on: its own, or (Administration) its first section. */
const firstPage = (m: Module, access: MyAccess | null) => (PAGES[m.code] ? m.code : modulePages(m, access)[0]?.key ?? m.code);

/** Each page's icon in the navigation (and the top bar's Go to list). */
const PAGE_ICONS: Record<string, ReactNode> = {
  SPACES: <SpacesIcon />,
  KNOWLEDGE_BASES: <BookIcon />,
  DOC_CHECKER: <DocCheckIcon />,
  BUSINESS_DOMAINS: <GlobeIcon />,
  DATA_PRODUCTS: <GridIcon />,
  PRODUCT_MONITORING: <TrendIcon />,
  DATA_PRODUCT_CATALOG: <DatabaseIcon />,
  KNOWLEDGE_PRODUCT_CATALOG: <LibraryIcon />,
  MY_SUBSCRIPTIONS: <BookmarkIcon />,
  ADMIN_USERS: <UserIcon />,
  ADMIN_GROUPS: <UsersIcon />,
  ADMIN_ROLES: <KeyIcon />,
  ADMIN_WORKFLOWS: <FlowIcon />,
  ADMIN_AUDIT: <HistoryIcon />,
  APPROVALS: <ApprovalsIcon />,
};

function navItems(modules: Module[], access: MyAccess | null): NavItem[] {
  const out: NavItem[] = [];
  for (const m of modules) {
    const group = NAV_GROUPS.find((g) => g.codes.includes(m.code));
    if (!group) {
      out.push({ key: m.code, label: m.name, icon: ICONS[m.icon] ?? <ModuleIcon /> });
    } else if (!out.some((i) => i.key === group.key)) {
      const children = group.codes.flatMap((code) => {
        const c = modules.find((x) => x.code === code);
        return c ? modulePages(c, access).map((p) => ({ ...p, icon: PAGE_ICONS[p.key] ?? <ModuleIcon /> })) : [];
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
  ...Object.fromEntries(ADMIN_SECTIONS.map((s) => [s.key, (p: ModulePageProps) => <AdminSectionPage {...p} section={s.key} />])),
  KNOWLEDGE_BASES: (p) => <KnowledgeBasesPage {...p} />,
  DOC_CHECKER: (p) => <DocCheckerPage {...p} />,
  SPACES: (p) => <SpacesPage {...p} />,
  APPROVALS: (p) => <ApprovalsPage {...p} />,
  DATA_PRODUCTS: (p) => <ProductDashboardPage {...p} />,
  BUSINESS_DOMAINS: (p) => <BusinessDomainsPage {...p} />,
  PRODUCT_MONITORING: (p) => <MonitoringPage {...p} />,
  DATA_PRODUCT_CATALOG: (p) => <DataProductCatalogPage {...p} />,
  KNOWLEDGE_PRODUCT_CATALOG: (p) => <KnowledgeProductCatalogPage {...p} />,
  MY_SUBSCRIPTIONS: (p) => <MySubscriptionsPage {...p} />,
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
        // Keep the current page if its module is still there; otherwise open the first module.
        setActive((cur) => {
          const m = moduleOf(a.modules, a, cur);
          if (m && cur) return cur === m.code ? firstPage(m, a) : cur;
          return a.modules[0] ? firstPage(a.modules[0], a) : null;
        });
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

  const items = navItems(access?.modules ?? [], access);
  const module = moduleOf(access?.modules ?? [], access, active);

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
    const render = PAGES[active ?? module.code];
    page = render ? (
      <Fragment key={`${active}:${opening?.n ?? 0}`}>
        {render({
          token, user, access, module, onAccessChanged: load, onSessionEnded,
          onOpenItem: (code, id) => { setOpening((o) => ({ code, id, n: (o?.n ?? 0) + 1 })); setActive(code); },
          openItemId: opening?.code === active ? opening.id : undefined,
        })}
      </Fragment>
    ) : (
      <div className="page">
        <div className="page-head">
          <h1 className="page__title">{module.name}</h1>
        </div>
        <p className="page__lede">This module isn't available in Lumen One's web app yet.</p>
      </div>
    );
  }

  return (
    <div className="shell">
      <Sidebar items={items} active={active} collapsed={collapsed} onToggle={toggle}
        onNavigate={(code) => { setOpening(null); setActive(code); }} />
      <div className="shell__right">
        <TopBar user={user} items={items} active={active} onSignOut={onSignOut}
          onNavigate={(code) => { setOpening(null); setActive(code); }} />
        <main className="shell__main">{page}</main>
      </div>
    </div>
  );
}
