import { useEffect, useRef } from "react";
import type { Schedule } from "../../api/knowledgeBases";
import { FieldError } from "../../components/Form";
import { Select } from "../../components/Select";

export interface SyncValue {
  schedule: Schedule;
  time: string; // "HH:MM"
  days: number[]; // 0 = Monday … 6 = Sunday
}

export const DEFAULT_SYNC: SyncValue = { schedule: "MANUAL", time: "02:00", days: [0, 1, 2, 3, 4, 5, 6] };

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
// 00:00, 00:15 … 23:45 (24-hour clock)
const TIMES = Array.from({ length: 96 }, (_, i) =>
  `${String(Math.floor(i / 4)).padStart(2, "0")}:${String((i % 4) * 15).padStart(2, "0")}`);

/** "Asia/Singapore" -> "Singapore" */
export const zoneName = (tz: string) => tz.split("/").pop()?.replace(/_/g, " ") ?? tz;

/** "Manual", "Daily at 02:00", "Weekdays at 07:30", "Mon, Wed at 07:30" */
export function describeSync(schedule: Schedule, time: string, days: number[]): string {
  if (schedule !== "DAILY") return "Manual";
  const set = [...days].sort();
  const when =
    set.length === 7 ? "Daily" : set.join() === "0,1,2,3,4" ? "Weekdays" : set.join() === "5,6" ? "Weekends" : set.map((d) => DAYS[d]).join(", ");
  return `${when} at ${time}`;
}

/** The Sync choice (Manual / Daily) and, for Daily, the time and the days. Inside a <Form>. */
export function SyncFields({ value, onChange, timezone }: { value: SyncValue; onChange: (v: SyncValue) => void; timezone: string }) {
  const first = useRef<HTMLInputElement>(null);
  useEffect(() => {
    first.current?.setCustomValidity(value.days.length ? "" : "Choose at least one day.");
  }, [value.days]);

  // Every quarter hour; a time saved earlier at another minute stays selectable.
  const times = TIMES.includes(value.time) ? TIMES : [...TIMES, value.time].sort();

  function toggleDay(d: number) {
    const days = value.days.includes(d) ? value.days.filter((x) => x !== d) : [...value.days, d].sort();
    onChange({ ...value, days });
  }

  return (
    <>
      <label className="form-field">
        <span>Sync</span>
        <Select value={value.schedule} onChange={(e) => onChange({ ...value, schedule: e.target.value as Schedule })}>
          <option value="MANUAL">Manual</option>
          <option value="DAILY">Daily</option>
        </Select>
      </label>
      {value.schedule === "DAILY" && (
        <div className="form-stack">
          <label className="form-field">
            <span>Time ({zoneName(timezone)})</span>
            <Select value={value.time} onChange={(e) => onChange({ ...value, time: e.target.value })}>
              {times.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </Select>
          </label>
          <fieldset className="form-field day-picks">
            <legend>Days</legend>
            <div className="day-picks__list">
              {DAYS.map((label, d) => (
                <label key={label} className="day-pick">
                  <input ref={d === 0 ? first : undefined} type="checkbox" name="sync_days" checked={value.days.includes(d)}
                    onChange={() => toggleDay(d)} />
                  <span>{label}</span>
                </label>
              ))}
            </div>
            <FieldError name="sync_days" />
          </fieldset>
        </div>
      )}
    </>
  );
}
