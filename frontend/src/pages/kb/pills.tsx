import type { ItemStatus, KbStatus, Run } from "../../api/knowledgeBases";

type Tone = "ok" | "info" | "warn" | "bad" | "muted";

const KB: Record<KbStatus, [string, Tone]> = {
  NEW: ["Not synced", "muted"],
  SYNCING: ["Syncing", "info"],
  READY: ["Ready", "ok"],
  PARTIAL: ["Partly synced", "warn"],
  FAILED: ["Failed", "bad"],
};

// Two colours only: green for available items (in the knowledge base after the sync), red for
// unavailable ones (not in it).
const ITEM: Record<ItemStatus, [string, Tone]> = {
  ADDED: ["Added", "ok"],
  MODIFIED: ["Modified", "ok"],
  UNMODIFIED: ["Unmodified", "ok"],
  DELETED: ["Deleted", "bad"],
  FAILED: ["Failed", "bad"],
  SKIPPED: ["Skipped", "bad"],
  BLOCKED: ["Blocked", "bad"],
};

const RUN: Record<Run["status"], [string, Tone]> = {
  RUNNING: ["Running", "info"],
  SUCCEEDED: ["Succeeded", "ok"],
  PARTIAL: ["Partly synced", "warn"],
  FAILED: ["Failed", "bad"],
};

export const ITEM_STATUSES = Object.keys(ITEM) as ItemStatus[];
export const KB_STATUSES = Object.keys(KB) as KbStatus[];
export const itemLabel = (s: ItemStatus) => ITEM[s][0];
export const kbLabel = (s: KbStatus) => KB[s][0];

function Pill({ label, tone }: { label: string; tone: Tone }) {
  return (
    <span className={`pill pill--${tone}`}>
      {label}
    </span>
  );
}

export const KbStatusPill = ({ status }: { status: KbStatus }) => <Pill label={KB[status][0]} tone={KB[status][1]} />;
export const ItemStatusPill = ({ status }: { status: ItemStatus }) => <Pill label={ITEM[status][0]} tone={ITEM[status][1]} />;
export const RunStatusPill = ({ status }: { status: Run["status"] }) => <Pill label={RUN[status][0]} tone={RUN[status][1]} />;

/** A sync's type: Daily when the schedule started it, otherwise Manual (Sync now, a settings change,
 *  or CREATE: the first sync after creating, in runs from before creating stopped syncing). */
export const TRIGGER_LABEL: Record<Run["trigger"], string> = {
  CREATE: "Manual",
  MANUAL: "Manual",
  SCHEDULE: "Daily",
  SETTINGS: "Manual",
};
