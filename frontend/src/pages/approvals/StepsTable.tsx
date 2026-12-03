import { stepWho, type StepBrief } from "../../api/workflows";

/** The steps of a flow, in order: who each is for and where its outcomes go. */
/** `codes`: show each step's type code under its name (Administration's workflow editor); spaces leave it off. */
export function StepsTable({ steps, on, codes = false }: {
  steps: StepBrief[];
  on?: Record<string, Record<string, string>>;
  codes?: boolean;
}) {
  return (
    <table className="data-table data-table--wrap steps-table">
      <colgroup>
        <col style={{ width: "40px" }} />
        <col />
        <col style={{ width: "26%" }} />
        {on && <col style={{ width: "38%" }} />}
      </colgroup>
      <thead>
        <tr>
          <th scope="col">#</th>
          <th scope="col">Step</th>
          <th scope="col">Who</th>
          {on && <th scope="col">Then</th>}
        </tr>
      </thead>
      <tbody>
        {steps.map((s, i) => (
          <tr key={s.id}>
            <td>{i + 1}</td>
            <td>
              {s.name}
              {codes && (
                <>
                  <br />
                  <span className="muted">{s.type}</span>
                </>
              )}
            </td>
            <td>{stepWho(s)}</td>
            {on && (
              <td>
                <div className="flow-on">
                  {Object.entries(on[s.id] ?? {}).map(([outcome, target]) => (
                    <span key={outcome}>{`${outcome} → ${target}`}</span>
                  ))}
                </div>
              </td>
            )}
          </tr>
        ))}
      </tbody>
    </table>
  );
}
