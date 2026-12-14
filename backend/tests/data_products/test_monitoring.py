"""Product Monitoring: each data contract's quality check runs, as the check job writes them, read back
through the API (the list with each contract's last run, a contract's runs, and one run's report). A data
contract is seen through the data products that use it."""

import uuid
from datetime import timedelta

from sqlalchemy import select

from app.data_products.models import DpPort, DcQualityRule, DcQualityRun
from app.db.base import utcnow
from app.db.session import new_session

from .test_data_products import CHECKED, _create, named


def _run(dp_id: str, hours_ago: float, failing: dict[str, str], minutes=3) -> str:
    """Write a run of the data product's output contract as the check job would: every rule passes
    except those named in `failing` (rule name -> why)."""
    with new_session() as db:
        contract_id = db.scalar(select(DpPort.contract_id).where(DpPort.dp_id == uuid.UUID(dp_id), DpPort.kind == "OUTPUT"))
        rules = db.scalars(select(DcQualityRule).where(DcQualityRule.contract_id == contract_id,
                                                       DcQualityRule.type != "text")).all()
        start = utcnow() - timedelta(hours=hours_ago)
        bad = [r for r in rules if (r.name or r.metric) in failing]
        run = DcQualityRun(contract_id=contract_id, started_at=start,
                           finished_at=start + timedelta(minutes=minutes), status="FAILED" if bad else "PASSED",
                           total=len(rules), passed=len(rules) - len(bad), failed=len(bad),
                           error=f"{len(bad)} of {len(rules)} checks failed: " + "; ".join(r.name for r in bad) if bad else None,
                           results=[{"rule_id": str(r.id), "status": "FAILED" if failing.get(r.name or r.metric) else "PASSED",
                                     "error": failing.get(r.name or r.metric)} for r in reversed(rules)])  # any order
        db.add(run)
        db.commit()
        return str(run.id)


URL = "/api/data-products/data-contracts"


def _output(client, headers) -> dict:
    return next(c for c in client.get(URL, headers=headers).json()["items"] if c["name"] == "sales")


def test_the_list_shows_each_data_contract_and_its_last_run(client, login):
    admin = login("admin")
    dp = _create(client, admin, outputs=(CHECKED,))
    _run(dp["id"], 30, {"Has rows": "0 rows; must be more than 0"})
    _run(dp["id"], 2, {})

    page = client.get(URL, headers=admin).json()
    assert page["total"] == 2
    by_name = {c["name"]: c for c in page["items"]}
    assert by_name["pos-feed"]["last_run"] is None and by_name["pos-feed"]["products"] == 1
    last = by_name["sales"]["last_run"]
    assert (by_name["sales"]["odcs_id"], by_name["sales"]["version"], last["status"], last["total"], last["passed"],
            last["failed"], last["pass_rate"]) == ("sales-contract", "1.1.0", "PASSED", 4, 4, 0, 100.0)

    assert [c["name"] for c in client.get(f"{URL}?status=NONE", headers=admin).json()["items"]] == ["pos-feed"]
    assert [c["name"] for c in client.get(f"{URL}?status=PASSED", headers=admin).json()["items"]] == ["sales"]
    assert client.get(f"{URL}?q=pos", headers=admin).json()["total"] == 1
    assert [c["name"] for c in client.get(f"{URL}?sort=rate", headers=admin).json()["items"]] == ["sales", "pos-feed"]
    assert client.get(URL, headers=login("analyst")).json()["total"] == 0  # no data product of theirs uses them


def test_data_products_using_a_data_contract_share_its_runs(client, login):
    admin, analyst = login("admin"), login("analyst")
    first = _create(client, admin, outputs=(CHECKED,))
    second = _create(client, admin, product=named("Second"), outputs=(CHECKED,), domain={"id": None})
    _run(first["id"], 1, {})
    sales = _output(client, admin)
    assert sales["products"] == 2 and sales["last_run"]["status"] == "PASSED"
    products = client.get(f"{URL}/{sales['id']}/products", headers=admin).json()["items"]
    assert [(d["name"], d["kind"], d["port_name"]) for d in products] == [
        ("Retail sales", "OUTPUT", "sales"), ("Second", "OUTPUT", "sales")]

    # Shared with the analyst through the second data product only: they see the contract, its runs, and
    # that one data product.
    assert client.get(f"{URL}/{sales['id']}", headers=analyst).status_code == 404
    client.post(f"/api/data-products/{second['id']}/members", headers=admin,
                json={"people": [{"lan_id": "analyst"}], "role": "VIEWER"})
    seen = _output(client, analyst)
    assert seen["id"] == sales["id"] and seen["products"] == 1
    assert [d["name"] for d in client.get(f"{URL}/{sales['id']}/products", headers=analyst).json()["items"]] == ["Second"]
    assert client.get(f"{URL}/{sales['id']}/runs", headers=analyst).json()["total"] == 1


def test_a_contracts_runs_and_one_runs_report(client, login):
    admin = login("admin")
    dp = _create(client, admin, outputs=(CHECKED,))
    old = _run(dp["id"], 24 * 10, {})
    new = _run(dp["id"], 1, {"Has rows": "0 rows; must be more than 0", "duplicateValues": "3 rows; must be 0"})
    base = f"{URL}/{_output(client, admin)['id']}"

    one = client.get(base, headers=admin).json()
    assert one["last_run"]["id"] == new and one["last_run"]["pass_rate"] == 50.0
    assert one["last_run"]["error"] == "2 of 4 checks failed: Has rows; "

    runs = client.get(f"{base}/runs", headers=admin).json()
    assert [r["id"] for r in runs["items"]] == [new, old]
    assert [r["id"] for r in client.get(f"{base}/runs?days=7", headers=admin).json()["items"]] == [new]
    assert [r["id"] for r in client.get(f"{base}/runs?status=PASSED", headers=admin).json()["items"]] == [old]

    report = client.get(f"{base}/runs/{new}", headers=admin).json()
    assert (report["run"]["failed"], report["total"]) == (2, 4)
    assert [(c["name"], c["column"], c["status"], c["error"]) for c in report["items"]] == [
        ("Has rows", None, "FAILED", "0 rows; must be more than 0"),
        ("Loaded on time", None, "PASSED", None),
        ("duplicateValues", "order_id", "FAILED", "3 rows; must be 0"),
        ("invalidValues", "status", "PASSED", None)]
    failed = client.get(f"{base}/runs/{new}?status=FAILED&sort=error", headers=admin).json()
    assert [c["error"] for c in failed["items"]] == ["0 rows; must be more than 0", "3 rows; must be 0"]
    assert client.get(f"{base}/runs/{new}?q=order_id", headers=admin).json()["total"] == 1

    csv = client.get(f"{base}/runs/{new}/results.csv?status=FAILED", headers=admin)
    assert csv.status_code == 200 and csv.text.splitlines() == [
        "Check,Table,Column,Status,Error message",
        "Has rows,sales.orders,,FAILED,0 rows; must be more than 0",
        "duplicateValues,sales.orders,order_id,FAILED,3 rows; must be 0"]


def test_missing_contracts_and_runs(client, login):
    admin = login("admin")
    dp = _create(client, admin, outputs=(CHECKED,))
    run = _run(dp["id"], 1, {})
    base = f"{URL}/{_output(client, admin)['id']}"
    assert client.get(f"{base}/runs/{run}", headers=login("analyst")).status_code == 404
    assert client.get(f"{URL}/{uuid.uuid4()}", headers=admin).status_code == 404
    assert client.get(f"{base}/runs/{uuid.uuid4()}", headers=admin).status_code == 404
