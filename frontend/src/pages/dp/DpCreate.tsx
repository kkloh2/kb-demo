import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  checkContracts,
  CONTRACT_ACCEPT,
  createDp,
  isContractFile,
  newDpId,
  type Contracts,
  type DpDetail,
  type PortReview,
} from "../../api/dataProducts";
import { ApiError } from "../../api/http";
import { APPROVAL_ACCEPT, approvalWrong, isApprovalFile } from "../../api/knowledgeBases";
import { Alert } from "../../components/common";
import { FileDrop } from "../../components/FileDrop";
import { Form } from "../../components/Form";
import { BackIcon, ForwardIcon, PlusIcon } from "../../components/Icons";

const STEPS = ["Product contract", "Input ports", "Output ports", "Approval", "Review"] as const;
const OUTPUTS = 2; // the step whose Next has the server read the contracts
const REVIEW = STEPS.length - 1;

/** At most this many contracts per kind of port (the backend's MAX_PORT_FILES). */
const MAX_PORT_FILES = 50;

const contractWrong = (names: string[]) => `${names.join(", ")}: use YAML files (.yaml or .yml).`;

/** Label | value rows, read only. */
function Fields({ rows }: { rows: { label: string; value: ReactNode }[] }) {
  return (
    <table className="data-table data-table--wrap data-table--fields">
      <colgroup>
        <col style={{ width: "28%" }} />
        <col />
      </colgroup>
      <thead>
        <tr>
          <th scope="col">Field</th>
          <th scope="col">Value</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.label}>
            <td>{r.label}</td>
            <td>{r.value}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const notSet = <span className="muted">Not set</span>;
const text = (s: string) => s || notSet;

/** One kind of port: Port | Contract | Version | File | Tables. */
function PortTable({ title, ports }: { title: string; ports: PortReview[] }) {
  return (
    <section className="dp-review" aria-label={title}>
      <h3 className="panel__title">{title}</h3>
      <table className="data-table data-table--wrap">
        <colgroup>
          <col style={{ width: "18%" }} />
          <col style={{ width: "20%" }} />
          <col style={{ width: "10%" }} />
          <col style={{ width: "20%" }} />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th scope="col">Port</th>
            <th scope="col">Contract</th>
            <th scope="col">Version</th>
            <th scope="col">File</th>
            <th scope="col">Tables</th>
          </tr>
        </thead>
        <tbody>
          {ports.map((p) => (
            <tr key={p.port_name}>
              <td>{p.port_name}</td>
              <td>{text(p.contract_name)}</td>
              <td>{text(p.contract_version)}</td>
              <td>{p.file_name}</td>
              <td>{p.tables.length ? p.tables.map((t) => t.physical_name).join(", ") : notSet}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

/**
 * Create a data product in a pop-up, in five steps: the product contract (ODPS), the contracts (ODCS)
 * of its input ports, then of its output ports (Next there has the server read them all, and what's
 * wrong shows there), the approval evidence, and Review. Review: what the contracts say (name, version, ports and
 * their tables), and Create. No domain is picked: the server puts it in the domain named like the
 * product contract's domain, if there is one (a domain is optional for now). The name and description come from the product contract.
 */
export function DpCreate({ token, onCancel, onCreated, onSessionEnded }: {
  token: string;
  onCancel: () => void;
  onCreated: (dp: DpDetail) => void;
  onSessionEnded: (message: string) => void;
}) {
  const [step, setStep] = useState(0);
  const [product, setProduct] = useState<File | null>(null);
  const [inputs, setInputs] = useState<File[]>([]);
  const [outputs, setOutputs] = useState<File[]>([]);
  const [read, setRead] = useState<Contracts | null>(null); // what the server read from the contracts
  // The new data product's id: asked for on opening, shown in Review, and used to create it.
  const [dpId, setDpId] = useState<string | null>(null);
  const [evidence, setEvidence] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const body = useRef<HTMLDivElement>(null);

  // A message shows at the top of the step: bring it into view (Review is often scrolled down).
  useEffect(() => {
    if (error) body.current?.scrollTo({ top: 0 });
  }, [error]);

  const fail = (err: unknown) => {
    if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
    else setError(err instanceof Error ? err.message : "Something went wrong.");
  };

  useEffect(() => {
    let live = true;
    newDpId(token)
      .then((made) => live && setDpId(made.id))
      .catch((err) => {
        if (!live) return;
        if (err instanceof ApiError && err.status === 401) onSessionEnded(err.message);
        else setError(err instanceof Error ? err.message : "Couldn't get an id for the data product.");
      });
    return () => {
      live = false;
    };
  }, [token, onSessionEnded]);

  /** Any change to the contracts means they're read again on Next. */
  const changed = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setRead(null);
  };

  async function next(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (step === OUTPUTS) {
      setBusy(true);
      try {
        const got = await checkContracts(token, { product: product!, inputs, outputs });
        setRead(got);
        setStep(step + 1);
      } catch (err) {
        fail(err);
      } finally {
        setBusy(false);
      }
    } else if (step < REVIEW) {
      setStep(step + 1);
    } else {
      setBusy(true);
      try {
        onCreated(await createDp(token, { id: dpId! }, { product: product!, inputs, outputs },
          evidence));
      } catch (err) {
        fail(err);
        setBusy(false);
      }
    }
  }

  const stepDone = [!!product, inputs.length > 0, !!product && inputs.length > 0 && outputs.length > 0, evidence.length > 0];
  const portsOf = (kind: PortReview["kind"]) => read?.ports.filter((p) => p.kind === kind) ?? [];

  return (
    <Form onSubmit={next}>
      <div className="modal__body" ref={body}>
        <ol className="steps" aria-label="Steps">
          {STEPS.map((s, i) => (
            <li key={s} className="steps__item" aria-current={i === step ? "step" : undefined} data-done={i < step || undefined}>
              <span className="steps__num">{i + 1}</span>
              {s}
            </li>
          ))}
        </ol>

        <Alert>{error}</Alert>

        {step === 0 && (
          <FileDrop files={product ? [product] : []} onChange={(fs) => changed(setProduct)(fs[0] ?? null)}
            accept={CONTRACT_ACCEPT} allowed={isContractFile} wrongMessage={contractWrong} label="Product contract"
            disabled={busy} max={1} />
        )}

        {step === 1 && (
          <FileDrop files={inputs} onChange={changed(setInputs)} accept={CONTRACT_ACCEPT} allowed={isContractFile}
            wrongMessage={contractWrong} label="Input port contracts" disabled={busy} max={MAX_PORT_FILES} />
        )}

        {step === OUTPUTS && (
          <FileDrop files={outputs} onChange={changed(setOutputs)} accept={CONTRACT_ACCEPT} allowed={isContractFile}
            wrongMessage={contractWrong} label="Output port contracts" disabled={busy} max={MAX_PORT_FILES} />
        )}

        {step === 3 && (
          <FileDrop files={evidence} onChange={setEvidence} accept={APPROVAL_ACCEPT} allowed={isApprovalFile}
            wrongMessage={approvalWrong} label="Approval evidence" />
        )}

        {step === REVIEW && read && (
          <>
            <section className="dp-review" aria-label="Data product">
              <h3 className="panel__title">Data product</h3>
              <Fields rows={[
                { label: "Data product ID", value: dpId },
                { label: "Name", value: read.product_name },
                { label: "Version", value: text(read.product_version) },
                { label: "Status", value: text(read.product_status) },
                { label: "Domain", value: text(read.product_domain) },
                { label: "Tenant", value: text(read.product_tenant) },
                { label: "Description", value: text(read.description) },
                { label: "Owners", value: read.owners.length ? read.owners.join(", ") : notSet },
                { label: "Product contract", value: product?.name },
              ]} />
            </section>
            <PortTable title="Input ports" ports={portsOf("INPUT")} />
            <PortTable title="Output ports" ports={portsOf("OUTPUT")} />
            <section className="dp-review" aria-label="Approval evidence">
              <h3 className="panel__title">Approval evidence</h3>
              <Fields rows={evidence.map((f, i) => ({ label: `File ${i + 1}`, value: f.name }))} />
            </section>
          </>
        )}
      </div>
      <div className="modal__footer">
        <button type="button" className="btn-secondary" onClick={onCancel}>
          Cancel
        </button>
        {step > 0 && (
          <button type="button" className="btn-secondary" disabled={busy}
            onClick={() => { setError(null); setStep(step - 1); }}>
            <BackIcon />
            Back
          </button>
        )}
        {step < REVIEW ? (
          <button type="submit" className="btn-primary btn--icon-end" disabled={busy || !dpId || !stepDone[step]}>
            {step === OUTPUTS && busy ? "Reading…" : "Next"}
            <ForwardIcon />
          </button>
        ) : (
          <button type="submit" className="btn-primary" disabled={busy || !read}>
            <PlusIcon />
            {busy ? "Creating…" : "Create"}
          </button>
        )}
      </div>
    </Form>
  );
}
