import { useSyncExternalStore } from "react";
import type { CheckResult } from "../../api/docChecker";

/**
 * The Document checker's results, kept in the browser's memory for the signed-in session: moving to
 * another page and back keeps them (and checks still running carry on), while signing out or
 * reloading the page drops them. Nothing is stored on the server or in the browser's storage.
 */
export type Row = {
  key: number;
  file_name: string;
  file_type: string;
  status: "RUNNING" | "DONE" | "FAILED";
  result: CheckResult | null;
  error: string | null;
};

type State = { rows: Row[]; checking: boolean };

let state: State = { rows: [], checking: false };
let nextKey = 1;
let generation = 0; // bumped on clear: a check still running for the last session stops
const listeners = new Set<() => void>();

function set(next: Partial<State>) {
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

export const docChecks = {
  add(rows: Omit<Row, "key">[]): Row[] {
    const made = rows.map((r) => ({ ...r, key: nextKey++ }));
    set({ rows: [...made, ...state.rows] });
    return made;
  },
  update(key: number, patch: Partial<Row>) {
    set({ rows: state.rows.map((r) => (r.key === key ? { ...r, ...patch } : r)) });
  },
  setChecking(checking: boolean) {
    set({ checking });
  },
  /** On sign-out: the next person on this browser starts with nothing. */
  clear() {
    generation++;
    set({ rows: [], checking: false });
  },
  generation: () => generation,
};

export function useDocChecks(): State {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}
