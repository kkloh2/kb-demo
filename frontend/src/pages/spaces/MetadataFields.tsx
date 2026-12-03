import type { MetadataPair } from "../../api/spaces";
import { PlusIcon, TrashIcon } from "../../components/Icons";

const BLANK: MetadataPair = { label: "", value: "" };

/** Edit a list of metadata fields (name and value), in order. There's always at least one row (a blank
 *  one when there are none; blank rows aren't saved): + on the last row adds another, the bin removes
 *  a row (on the only row, it clears it). */
export function MetadataFields({ value, onChange, label, nameLabel = "Field", valueLabel = "Value" }: {
  value: MetadataPair[];
  onChange: (pairs: MetadataPair[]) => void;
  label?: string;
  nameLabel?: string;
  valueLabel?: string;
}) {
  const rows = value.length ? value : [BLANK];
  const set = (i: number, patch: Partial<MetadataPair>) => onChange(rows.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  const remove = (i: number) => onChange(rows.length > 1 ? rows.filter((_, j) => j !== i) : []);
  const blank = (p: MetadataPair) => !p.label && !p.value;
  return (
    <div className="meta-fields">
      {label && <span className="meta-fields__label">{label}</span>}
      <div className="meta-fields__row meta-fields__head" aria-hidden="true">
        <span>{nameLabel}</span>
        <span>{valueLabel}</span>
        <span />
      </div>
      {rows.map((p, i) => (
        <div key={i} className="meta-fields__row">
          <input aria-label={`${nameLabel} ${i + 1}`} value={p.label} maxLength={64} placeholder="e.g. Country"
            onChange={(e) => set(i, { label: e.target.value })} />
          <input aria-label={`${valueLabel} ${i + 1}`} value={p.value} maxLength={512} placeholder="e.g. Singapore"
            onChange={(e) => set(i, { value: e.target.value })} />
          <span className="meta-fields__actions">
            <button type="button" className="row-btn row-btn--danger" aria-label={`Remove ${p.label || `field ${i + 1}`}`}
              disabled={rows.length === 1 && blank(p)} onClick={() => remove(i)}>
              <TrashIcon />
            </button>
            {i === rows.length - 1 ? (
              <button type="button" className="row-btn" aria-label="Add a field" onClick={() => onChange([...rows, BLANK])}>
                <PlusIcon />
              </button>
            ) : (
              <span className="row-btn row-btn--spacer" aria-hidden="true" />
            )}
          </span>
        </div>
      ))}
    </div>
  );
}

/** The fields that will be saved (blank rows left out), or why they can't be. */
export function checkFields(pairs: MetadataPair[]): { pairs: MetadataPair[]; error: string | null } {
  const kept = pairs.map((p) => ({ label: p.label.trim(), value: p.value.trim() })).filter((p) => p.label || p.value);
  if (kept.some((p) => !p.label)) return { pairs: kept, error: "Give every field a name." };
  const names = kept.map((p) => p.label.toLowerCase());
  const twice = names.find((n, i) => names.indexOf(n) !== i);
  if (twice) return { pairs: kept, error: `“${kept[names.indexOf(twice)].label}” is given twice.` };
  return { pairs: kept, error: null };
}
