import type { Check, ReportUnit } from "../../api/docChecker";
import { isWaiting } from "../../api/docChecker";

type Tone = "ok" | "info" | "warn" | "bad" | "muted";

/** A–B green, C amber, D–F red (the checker's grades). */
export function gradeTone(grade: string | null): Tone {
  if (grade === "A" || grade === "B") return "ok";
  if (grade === "C") return "warn";
  if (grade === "D" || grade === "F") return "bad";
  return "muted";
}

/** The same bands for a 0–100 score (85 / 70 / 55). */
export const scoreTone = (score: number): Tone => (score >= 70 ? "ok" : score >= 55 ? "warn" : "bad");

/** What a check shows where its grade goes: the grade, or that it's still running or couldn't run. */
export function resultLabel(c: Pick<Check, "status" | "grade">): [string, Tone] {
  if (isWaiting(c)) return ["Checking", "info"];
  if (c.status === "FAILED" || !c.grade) return ["Couldn't check", "muted"];
  return [`Grade ${c.grade}`, gradeTone(c.grade)];
}

export function ResultPill({ check }: { check: Pick<Check, "status" | "grade"> }) {
  const [label, tone] = resultLabel(check);
  return <span className={`pill pill--${tone}`}>{label}</span>;
}

const UNIT: Record<ReportUnit["status"], [string, Tone]> = {
  ok: ["OK", "ok"],
  check: ["Check", "warn"],
  fix: ["Fix", "bad"],
  blank: ["Blank", "muted"],
};
export const UNIT_STATUSES = Object.keys(UNIT) as ReportUnit["status"][];
export const unitLabel = (s: ReportUnit["status"]) => UNIT[s][0];

export function UnitPill({ status }: { status: ReportUnit["status"] }) {
  const [label, tone] = UNIT[status];
  return <span className={`pill pill--${tone}`}>{label}</span>;
}

/** A score as a short bar and its number. */
export function ScoreBar({ score }: { score: number }) {
  return (
    <span className="score-bar">
      <span className="score-bar__track" aria-hidden="true">
        <span className={`score-bar__fill score-bar__fill--${scoreTone(score)}`} style={{ width: `${Math.max(0, Math.min(100, score))}%` }} />
      </span>
      <span className="score-bar__value">{score}</span>
    </span>
  );
}
