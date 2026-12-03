import { useEffect, useRef } from "react";

/** The tick box in a table's header: every row that can be ticked, some of them (a dash), or none. */
export function SelectAll({ total, chosen, onChange }: { total: number; chosen: number; onChange: (all: boolean) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = chosen > 0 && chosen < total;
  }, [chosen, total]);
  return (
    <input ref={ref} type="checkbox" className="row-check" aria-label="Select all" disabled={total === 0}
      checked={total > 0 && chosen === total} onChange={(e) => onChange(e.target.checked)} />
  );
}
