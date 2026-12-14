import { useCallback, useState } from "react";
import type { DpList } from "../../api/dataProducts";
import type { ModulePageProps } from "../../layouts/AppShell";
import { Alert, success, warn, type Message } from "../../components/common";
import { DpDetail } from "./DpDetail";
import { ProductsPanel } from "./ProductsPanel";

/** The Product Dashboard (Data Product Factory): totals across the data products the person can see,
 *  then all of them (ProductsPanel). */
export function ProductDashboardPage({ token, onSessionEnded, openItemId }: ModulePageProps) {
  const [data, setData] = useState<DpList | null>(null);
  const [openId, setOpenId] = useState<string | null>(openItemId ?? null); // the data product shown
  const [notice, setNotice] = useState<Message | null>(null);
  const back = useCallback(() => setOpenId(null), []);
  const gone = useCallback(() => {
    setOpenId(null);
    setNotice(warn("That data product no longer exists, or isn't shared with you."));
  }, []);
  const st = data?.stats;

  if (openId)
    return <DpDetail key={openId} token={token} dpId={openId} back="All data products" onBack={back} onGone={gone}
      onDeleted={(name) => { setOpenId(null); setNotice(success(`Deleted ${name}.`)); }}
      onSessionEnded={onSessionEnded} />;

  return (
    <div className="page">
      <div className="page-head">
        <h1 className="page__title">Product Dashboard</h1>
      </div>

      <ul className="stats" aria-label="Summary">
        <li className="stat">
          <span className="stat__value">{st?.total ?? "–"}</span>
          <span className="stat__label">Data products</span>
        </li>
        <li className="stat">
          <span className="stat__value">{st?.product_domains ?? "–"}</span>
          <span className="stat__label">Product domains</span>
        </li>
      </ul>
      <Alert tone={notice?.tone} onClose={() => setNotice(null)}>{notice?.text}</Alert>
      <ProductsPanel token={token} onOpen={(d) => { setNotice(null); setOpenId(d.id); }} onLoaded={setData}
        onSessionEnded={onSessionEnded} />
    </div>
  );
}
