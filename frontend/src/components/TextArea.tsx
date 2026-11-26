import type { TextareaHTMLAttributes } from "react";

/**
 * Every multi-line text field: a fixed size that scrolls inside (no resize handle), a maximum
 * length the browser enforces, and a "12 / 500" count under it, on the right.
 */
export function TextArea({
  value,
  maxLength,
  rows = 4,
  ...props
}: Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "value" | "maxLength"> & { value: string; maxLength: number }) {
  return (
    <>
      <textarea {...props} rows={rows} value={value} maxLength={maxLength} />
      <span className="field-count" aria-live="polite">
        {value.length} / {maxLength}
      </span>
    </>
  );
}
