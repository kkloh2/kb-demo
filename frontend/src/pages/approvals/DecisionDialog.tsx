import { useState, type FormEvent } from "react";
import { DECIDE, type DecisionCode } from "../../api/approvals";
import { ApiError } from "../../api/http";
import { Alert } from "../../components/common";
import { FieldError, Form } from "../../components/Form";
import { BlockIcon, CheckIcon, EditIcon } from "../../components/Icons";
import { TextArea } from "../../components/TextArea";

export const DECISION_ICON: Record<DecisionCode, JSX.Element> = {
  approve: <CheckIcon />,
  request_changes: <EditIcon />,
  reject: <BlockIcon />,
};

/** The comment for a decision (needed to reject or request changes), then the decision. */
export function DecisionDialog({ decision, count, onCancel, onDecide, onSessionEnded }: {
  decision: DecisionCode;
  count: number; // how many are decided at once (the button says so)
  onCancel: () => void;
  onDecide: (comment: string) => Promise<void>;
  onSessionEnded: (m: string) => void;
}) {
  const d = DECIDE[decision];
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await onDecide(comment.trim());
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
      else setError(err instanceof Error ? err.message : "Couldn't record the decision.");
      setBusy(false);
    }
  }

  return (
    <Form onSubmit={submit}>
      <div className="modal__body">
        <Alert>{error}</Alert>
        <div className="form-grid form-grid--single">
          <label className="form-field">
            <span>{d.comment ? "Comment" : "Comment (optional)"}</span>
            <TextArea name="comment" value={comment} required={d.comment} autoFocus
              onChange={(e) => setComment(e.target.value)} />
            <FieldError name="comment" />
          </label>
        </div>
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className={decision === "reject" ? "btn-danger" : "btn-primary"} disabled={busy}>
          {DECISION_ICON[decision]}
          {busy ? "Saving…" : count > 1 ? `${d.label} ${count}` : d.label}
        </button>
      </div>
    </Form>
  );
}
