import type { SVGProps } from "react";

const base: SVGProps<SVGSVGElement> = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.8,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
};

export const SignOutIcon = () => (
  <svg {...base}>
    <path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3" />
    <path d="M10 17l-5-5 5-5" />
    <path d="M5 12h11" />
  </svg>
);

/** Fallback icon for a module that names an icon the UI doesn't have. */
export const ModuleIcon = () => (
  <svg {...base}>
    <rect x="4" y="4" width="7" height="7" rx="1.5" />
    <rect x="13" y="4" width="7" height="7" rx="1.5" />
    <rect x="4" y="13" width="7" height="7" rx="1.5" />
    <rect x="13" y="13" width="7" height="7" rx="1.5" />
  </svg>
);

/** Governance: a shield with a tick. */
export const ShieldIcon = () => (
  <svg {...base}>
    <path d="M12 3l7 3v6c0 4.2-2.9 7.6-7 9-4.1-1.4-7-4.8-7-9V6z" />
    <path d="M9 12l2 2 4-4" />
  </svg>
);

export const SettingsIcon = () => (
  <svg {...base}>
    <circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" />
  </svg>
);

export const PlusIcon = () => (
  <svg {...base}>
    <path d="M12 5v14M5 12h14" />
  </svg>
);

export const CloseIcon = () => (
  <svg {...base}>
    <path d="M6 6l12 12M18 6L6 18" />
  </svg>
);

export const ChevronIcon = ({ dir }: { dir: "left" | "right" | "down" }) => (
  <svg {...base}>
    <path d={dir === "left" ? "M15 6l-6 6 6 6" : dir === "right" ? "M9 6l6 6-6 6" : "M6 9l6 6 6-6"} />
  </svg>
);

export const PageEdgeIcon = ({ dir }: { dir: "first" | "last" }) => (
  <svg {...base}>
    <path d={dir === "first" ? "M17 6l-6 6 6 6M7 6v12" : "M7 6l6 6-6 6M17 6v12"} />
  </svg>
);

/** Panel outline with a chevron: points left to collapse, right to expand. */
export const PanelIcon = ({ expand = false }: { expand?: boolean }) => (
  <svg {...base}>
    <rect x="3" y="4" width="18" height="16" rx="2" />
    <path d="M9 4v16" />
    <path d={expand ? "M13.5 10l2 2-2 2" : "M15.5 10l-2 2 2 2"} />
  </svg>
);


export const SearchIcon = () => (
  <svg {...base}>
    <circle cx="11" cy="11" r="7" />
    <path d="M20 20l-3.5-3.5" />
  </svg>
);

export const EditIcon = () => (
  <svg {...base}>
    <path d="M4 20h4L19 9l-4-4L4 16z" />
    <path d="M13.5 6.5l4 4" />
  </svg>
);

export const TrashIcon = () => (
  <svg {...base}>
    <path d="M4 7h16M10 11v6M14 11v6" />
    <path d="M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3" />
  </svg>
);

export const CheckIcon = () => (
  <svg {...base}>
    <path d="M5 12.5l4.5 4.5L19 7.5" />
  </svg>
);

/** View details (e.g. where a user's access comes from). */
export const EyeIcon = () => (
  <svg {...base}>
    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z" />
    <circle cx="12" cy="12" r="3" />
  </svg>
);

/** People (manage a group's members). */
export const UsersIcon = () => (
  <svg {...base}>
    <circle cx="9" cy="8" r="3.5" />
    <path d="M2.5 20a6.5 6.5 0 0 1 13 0" />
    <path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14a6.5 6.5 0 0 1 3.5 6" />
  </svg>
);

/** Deactivate a user: a person with a bar through. */
export const UserOffIcon = () => (
  <svg {...base}>
    <circle cx="10" cy="8" r="3.5" />
    <path d="M3.5 20a6.5 6.5 0 0 1 11-4.7" />
    <path d="M16 16l5 5M21 16l-5 5" />
  </svg>
);

/** Reactivate a user: a person with a tick. */
export const UserCheckIcon = () => (
  <svg {...base}>
    <circle cx="10" cy="8" r="3.5" />
    <path d="M3.5 20a6.5 6.5 0 0 1 11-4.7" />
    <path d="M15.5 18.5l2 2 4-4.5" />
  </svg>
);

/** Sort button in a table header: both arrows; the inactive direction is dimmed. */
export const SortIcon = ({ dir }: { dir: "asc" | "desc" | "none" }) => (
  <svg {...base}>
    <g opacity={dir === "asc" ? 0.35 : 1}>
      <path d="M8 4v15" />
      <path d="M5 16l3 3 3-3" />
    </g>
    <g opacity={dir === "desc" ? 0.35 : 1}>
      <path d="M16 20V5" />
      <path d="M13 8l3-3 3 3" />
    </g>
  </svg>
);

/** Knowledge bases (navigation): an open book. */
export const BookIcon = () => (
  <svg {...base}>
    <path d="M12 6.5C10.5 5 8 4.5 4 4.5v14c4 0 6.5.5 8 2 1.5-1.5 4-2 8-2v-14c-4 0-6.5.5-8 2z" />
    <path d="M12 6.5v14" />
  </svg>
);

/** Data Product Factory (navigation): a database, three stacked discs. */
export const DatabaseIcon = () => (
  <svg {...base}>
    <ellipse cx="12" cy="5.5" rx="7.5" ry="2.5" />
    <path d="M4.5 5.5v6.5c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5V5.5" />
    <path d="M4.5 12v6.5c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5V12" />
  </svg>
);

/** Marketplace (navigation): a shop front, an awning over a door. */
export const StoreIcon = () => (
  <svg {...base}>
    <path d="M4 9.5 5.5 4h13L20 9.5" />
    <path d="M4 9.5a2.67 2.67 0 0 0 5.33 0 2.67 2.67 0 0 0 5.34 0 2.67 2.67 0 0 0 5.33 0" />
    <path d="M5.5 11.5V20h13v-8.5" />
    <path d="M10 20v-5h4v5" />
  </svg>
);

/** A table (a data product's contract table): a grid with a header row. */
export const TableIcon = () => (
  <svg {...base}>
    <rect x="3.5" y="4.5" width="17" height="15" rx="2" />
    <path d="M3.5 9.5h17M3.5 14.5h17M9.5 9.5v10" />
  </svg>
);

/** Sync now: two arrows in a circle. */
export const SyncIcon = () => (
  <svg {...base}>
    <path d="M20 12a8 8 0 0 1-14 5.3M4 12a8 8 0 0 1 14-5.3" />
    <path d="M18 3v4h-4M6 21v-4h4" />
  </svg>
);

export const FolderIcon = () => (
  <svg {...base}>
    <path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" />
  </svg>
);

export const FileIcon = () => (
  <svg {...base}>
    <path d="M6.5 3.5h7l4.5 4.5v12a1 1 0 0 1-1 1h-10.5a1 1 0 0 1-1-1v-15.5a1 1 0 0 1 1-1z" />
    <path d="M13.5 3.5V8H18" />
  </svg>
);

/** Back to the list: an arrow pointing left. */
export const BackIcon = () => (
  <svg {...base}>
    <path d="M19 12H5M11 6l-6 6 6 6" />
  </svg>
);

/** Errors and warnings: an exclamation mark in a circle. */
export const AlertIcon = () => (
  <svg {...base}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 7.5v5.5M12 16.5v.01" />
  </svg>
);

/** Information: an "i" in a circle. */
export const InfoIcon = () => (
  <svg {...base}>
    <circle cx="12" cy="12" r="9" />
    <path d="M12 11v5.5M12 7.5v.01" />
  </svg>
);

/** Forward to the next step: an arrow pointing right (the mirror of BackIcon). */
export const ForwardIcon = () => (
  <svg {...base}>
    <path d="M5 12h14M13 6l6 6-6 6" />
  </svg>
);

/** Download a file: an arrow down onto a tray. */
export const DownloadIcon = () => (
  <svg {...base}>
    <path d="M12 4v11M7 10l5 5 5-5" />
    <path d="M4.5 16.5v2a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-2" />
  </svg>
);

/** Document checker (navigation): a page with a tick. */
export const DocCheckIcon = () => (
  <svg {...base}>
    <path d="M13.5 3.5h-7a1 1 0 0 0-1 1v15a1 1 0 0 0 1 1h11a1 1 0 0 0 1-1V8z" />
    <path d="M13.5 3.5V8H18" />
    <path d="M9 14l2 2 4-4" />
  </svg>
);

/** Upload files: an arrow up out of a tray. */
export const UploadIcon = () => (
  <svg {...base}>
    <path d="M12 15V4M7 9l5-5 5 5" />
    <path d="M4.5 16.5v2a1.5 1.5 0 0 0 1.5 1.5h12a1.5 1.5 0 0 0 1.5-1.5v-2" />
  </svg>
);

/** A check's report: a clipboard with a tick. */
export const ReportIcon = () => (
  <svg {...base}>
    <rect x="5.5" y="4.5" width="13" height="16" rx="1.5" />
    <path d="M9.5 3h5v3h-5z" />
    <path d="M9 13l2 2 4-4" />
  </svg>
);

/** Spaces (navigation): stacked layers. */
export const SpacesIcon = () => (
  <svg {...base}>
    <path d="M12 3.5l8.5 4.5-8.5 4.5L3.5 8z" />
    <path d="M3.5 12l8.5 4.5 8.5-4.5" />
    <path d="M3.5 16l8.5 4.5 8.5-4.5" />
  </svg>
);

/** Approvals: a clipboard with a tick. */
export const ApprovalsIcon = () => (
  <svg {...base}>
    <rect x="5" y="4.5" width="14" height="16" rx="2" />
    <path d="M9 4.5V3.5h6v1" />
    <path d="M9 12.5l2 2 4-4" />
  </svg>
);

/** Send for approval: a paper plane. */
export const SendIcon = () => (
  <svg {...base}>
    <path d="M21 3L10 14" />
    <path d="M21 3l-6.5 18-4.5-7-7-4.5z" />
  </svg>
);

/** Reject: a circle with a line through it. */
export const BlockIcon = () => (
  <svg {...base}>
    <circle cx="12" cy="12" r="8.5" />
    <path d="M6 6l12 12" />
  </svg>
);

/** Restore an earlier version: an arrow turning back. */
export const RestoreIcon = () => (
  <svg {...base}>
    <path d="M4 12a8 8 0 1 0 2.3-5.6" />
    <path d="M4 4v4h4" />
  </svg>
);


/* ---------- Navigation: one icon per page (see AppShell's PAGE_ICONS) ---------- */

/** Business Domains: a globe. */
export const GlobeIcon = () => (
  <svg {...base}>
    <circle cx="12" cy="12" r="9" />
    <path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18" />
  </svg>
);

/** Product Dashboard: four tiles. */
export const GridIcon = () => (
  <svg {...base}>
    <rect x="3.5" y="3.5" width="7" height="7" rx="1.5" />
    <rect x="13.5" y="3.5" width="7" height="7" rx="1.5" />
    <rect x="3.5" y="13.5" width="7" height="7" rx="1.5" />
    <rect x="13.5" y="13.5" width="7" height="7" rx="1.5" />
  </svg>
);

/** Product Monitoring: a line going up. */
export const TrendIcon = () => (
  <svg {...base}>
    <path d="M3 17l6-6 4 4 8-8" />
    <path d="M15 7h6v6" />
  </svg>
);

/** Knowledge Product Catalog: books on a shelf. */
export const LibraryIcon = () => (
  <svg {...base}>
    <path d="M5 4v16M9 4v16M13 5l4 15" />
    <path d="M3 20h18" />
  </svg>
);

/** My Subscriptions: a bookmark. */
export const BookmarkIcon = () => (
  <svg {...base}>
    <path d="M6 4h12v17l-6-4-6 4z" />
  </svg>
);

/** Users: one person. */
export const UserIcon = () => (
  <svg {...base}>
    <circle cx="12" cy="8" r="4" />
    <path d="M4 21c0-4 3.6-7 8-7s8 3 8 7" />
  </svg>
);

/** Roles: a key. */
export const KeyIcon = () => (
  <svg {...base}>
    <circle cx="8" cy="15" r="4" />
    <path d="M11 12l9-9M16 7l3 3" />
  </svg>
);

/** Workflows: steps joined by a line. */
export const FlowIcon = () => (
  <svg {...base}>
    <rect x="3" y="4" width="6" height="5" rx="1" />
    <rect x="15" y="15" width="6" height="5" rx="1" />
    <path d="M6 9v4a2 2 0 0 0 2 2h7" />
  </svg>
);

/** Audit: a clock turning back. */
export const HistoryIcon = () => (
  <svg {...base}>
    <path d="M3 12a9 9 0 1 0 3-6.7L3 8" />
    <path d="M3 3v5h5M12 7v5l3 2" />
  </svg>
);
