import { DECISION_LABEL, type RequestHistory } from "../../api/approvals";
import { when } from "../../components/common";

type Tone = "ok" | "info" | "warn" | "bad" | "muted";
const OUTCOME: Record<string, { label: string; tone: Tone }> = {
  APPROVED: { label: DECISION_LABEL.APPROVED, tone: "ok" },
  REJECTED: { label: DECISION_LABEL.REJECTED, tone: "bad" },
  CHANGES_REQUESTED: { label: DECISION_LABEL.CHANGES_REQUESTED, tone: "warn" },
  CANCELLED: { label: "Withdrawn", tone: "muted" },
};

/** A subject's approval history, one row per round (newest first), with each decision's comment. */
export function HistoryTable({ items }: { items: RequestHistory[] }) {
  const rows = items.flatMap((h) => h.rounds.map((r) => ({ h, r })));
  if (rows.length === 0) return <p className="admin-message">Not submitted yet.</p>;
  return (
    <table className="data-table data-table--wrap">
      <colgroup>
        <col style={{ width: "100px" }} />
        <col style={{ width: "160px" }} />
        <col style={{ width: "26%" }} />
        <col />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Version</th>
          <th scope="col">Outcome</th>
          <th scope="col">Submitted</th>
          <th scope="col">Decision</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(({ h, r }) => {
          const o = r.outcome ? OUTCOME[r.outcome] : { label: "Waiting", tone: "info" as Tone };
          const d = r.decision;
          return (
            <tr key={`${h.id}:${r.round}`}>
              <td>
                {h.subject_version ?? "—"}
                {r.round > 1 && (
                  <>
                    <br />
                    <span className="muted">{`Round ${r.round}`}</span>
                  </>
                )}
              </td>
              <td>
                <span className={`pill pill--${o.tone}`}>{o.label}</span>
                <span className="history-step">{r.step}</span>
              </td>
              <td>
                {r.submitted_by?.name ?? "—"}
                <br />
                <span className="muted">{when(r.submitted_at)}</span>
              </td>
              <td>
                {d ? (
                  <>
                    {d.decided_by?.name ?? "—"}, <span className="muted">{when(d.decided_at)}</span>
                    {d.comment && <p className="history-comment">{d.comment}</p>}
                  </>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
