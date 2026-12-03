import type { TextareaHTMLAttributes } from "react";

/** Every description and comment box holds at most this many characters (the backend's TEXT_MAX). */
export const TEXT_MAX = 500;

/**
 * Every multi-line text field: a fixed size that scrolls inside (no resize handle), a maximum
 * length the browser enforces, and a "12 / 500" count under it, on the right.
 */
export function TextArea({
  value,
  maxLength = TEXT_MAX,
  rows = 4,
  ...props
}: Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "maxLength"> & { value: string; maxLength?: number }) {
  return (
    <>
      <textarea {...props} rows={rows} value={value} maxLength={maxLength} />
      <span className="field-count" aria-live="polite">
        {value.length} / {maxLength}
      </span>
    </>
  );
}
