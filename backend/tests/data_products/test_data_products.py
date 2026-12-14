"""Data products: domains (API), creating a product from its contracts (the product contract and one per
input and output port) and approval evidence, and who sees what."""

import json
import uuid

import pytest
from sqlalchemy import func, select

from app.data_products import contracts
from app.data_products.models import DpOdps, DcTableColumn, DcOdcs, DpPort, DcQualityRule
from app.db.base import uuid7
from app.db.session import new_session

APPROVAL = ("Approval.pdf", b"%PDF-1.4 approved by the data council", "application/pdf")

PRODUCT = """\
apiVersion: v1.0.0
kind: DataProduct
id: retail-sales
name: Retail sales
version: 1.2.0
status: active
description:
  purpose: Orders and customers
inputPorts:
  - name: source
    contractId: pos-feed
outputPorts:
  - name: sales
    contractId: sales-contract
"""

INPUT = """\
apiVersion: v3.1.0
kind: DataContract
id: pos-feed
name: pos-feed
version: 2.0.0
schema:
  - name: receipts
    physicalName: pos.receipts
    properties:
      - name: receipt_id
"""

TABLES = """\
apiVersion: v3.0.2
kind: DataContract
id: sales-contract
version: 1.0.0
status: active
schema:
  - name: orders
    physicalName: sales.orders
    properties:
      - name: order_id
        physicalType: BIGINT
        required: true
      - name: amount
        physicalType: DECIMAL(18, 2)
  - name: customers
    physicalName: sales.customers
    properties:
      - name: customer_id
        physicalType: BIGINT
"""

CHECKED = """\
apiVersion: v3.1.0
kind: DataContract
id: sales-contract
name: sales
version: 1.1.0
status: active
domain: Sales
tenant: retail
schema:
  - name: orders
    physicalName: sales.orders
    quality:
      - name: Has rows
        metric: rowCount
        mustBeGreaterThan: 0
        dimension: Completeness
        severity: error
        schedule: 0 6 * * *
        scheduler: cron
      - name: Loaded on time
        type: sql
        query: SELECT MAX(order_ts) FROM ${object}
        mustBeLessOrEqualTo: 24
        unit: hours
    properties:
      - name: order_id
        quality:
          - metric: duplicateValues
            mustBe: 0
            unit: rows
      - name: status
        quality:
          - rule: invalidValues
            arguments:
              validValues: [OPEN, PAID]
            mustBeBetween: [0, 5]
          - type: text
            description: Checked by hand every quarter.
"""


def _domain(client, headers, name="Sales"):
    r = client.post("/api/business-domains", headers=headers, json={"name": name, "description": "Sales data"})
    assert r.status_code == 201, r.text
    return r.json()


def named(name: str) -> str:
    """The product contract, for a data product with another name."""
    return PRODUCT.replace("name: Retail sales", f"name: {name}")


def _post(client, headers, body: dict, product=PRODUCT, inputs=(INPUT,), outputs=(TABLES,), approvals=(APPROVAL,)):
    body = {"id": str(uuid7()), **body}
    files = [("approvals", a) for a in approvals]
    if product is not None:
        files.append(("product_contract", ("product.yaml", product.encode(), "application/yaml")))
    files += [("input_contracts", (f"in{i}.yaml", t.encode(), "application/yaml")) for i, t in enumerate(inputs)]
    files += [("output_contracts", (f"out{i}.yml", t.encode(), "application/yaml")) for i, t in enumerate(outputs)]
    return client.post("/api/data-products", headers=headers, data={"data": json.dumps(body)}, files=files)


def _create(client, headers, **kw):
    domain = kw.pop("domain", None) or _domain(client, headers)
    r = _post(client, headers, {"business_domain_id": domain["id"], **kw.pop("body", {})}, **kw)
    assert r.status_code == 201, r.text
    return r.json()


def test_domain_is_optional(client, login):
    """Without a business_domain_id it's connected to the domain named like the product contract's domain, if
    there is one, and otherwise to none."""
    admin = login("admin")
    r = _post(client, admin, {})
    assert r.status_code == 201, r.text
    assert "business_domain_id" not in r.json()
    assert _post(client, admin, {}).status_code == 409  # one name among all data products
    listed = client.get("/api/data-products", headers=admin).json()
    assert [d["name"] for d in listed["items"]] == ["Retail sales"]

    payments = _domain(client, admin, "Payments")
    r = _post(client, admin, {}, product=named("Cards").replace("status: active", "status: active\ndomain: payments"))
    assert r.status_code == 201, r.text
    assert client.get(f"/api/business-domains/{payments['id']}", headers=admin).json()["products"] == 1
    got = client.get(f"/api/business-domains/{payments['id']}/products", headers=admin).json()
    assert [x["name"] for x in got["items"]] == ["Cards"]


def test_contract_domain_and_status_are_kept_for_the_list(client, login):
    """Read from the product contract when created: filtered, sorted and searched in the list."""
    admin = login("admin")
    a = _post(client, admin, {}, product=named("Alpha").replace("status: active", "status: active\ndomain: Sales"))
    b = _post(client, admin, {}, product=named("Beta").replace("status: active", "status: draft\ndomain: Risk"))
    assert a.status_code == b.status_code == 201, (a.text, b.text)
    assert (b.json()["product_domain"], b.json()["product_status"]) == ("Risk", "draft")
    got = client.get("/api/data-products", headers=admin).json()
    assert got["product_domains"] == ["Risk", "Sales"] and got["stats"] == {"total": 2, "product_domains": 2}
    assert [(d["name"], d["product_domain"], d["product_status"]) for d in got["items"]] == [
        ("Alpha", "Sales", "active"), ("Beta", "Risk", "draft")]
    names = lambda q: [d["name"] for d in client.get(f"/api/data-products?{q}", headers=admin).json()["items"]]
    assert names("product_domain=Risk") == ["Beta"]
    assert names("q=sales") == ["Alpha"]
    assert names("sort=domain") == ["Beta", "Alpha"]
    assert names("sort=product_status&dir=desc") == ["Beta", "Alpha"]
    assert names("sort=created&dir=desc") == ["Beta", "Alpha"]


def test_a_tables_columns_come_a_page_at_a_time(client, login):
    admin = login("admin")
    dp = _create(client, admin)
    out = next(c for c in dp["contracts"] if c["kind"] == "OUTPUT")
    url = f"/api/data-products/{dp['id']}/contracts/{out['id']}/columns"
    got = client.get(f"{url}?table=sales.orders", headers=admin)
    assert got.status_code == 200, got.text
    got = got.json()
    assert got["total"] == 2 and [c["name"] for c in got["items"]] == ["order_id", "amount"]  # the contract's order
    got = client.get(f"{url}?table=sales.orders&sort=name&dir=desc", headers=admin).json()
    assert [c["name"] for c in got["items"]] == ["order_id", "amount"]
    got = client.get(f"{url}?table=sales.orders&sort=name", headers=admin).json()
    assert [c["name"] for c in got["items"]] == ["amount", "order_id"]
    assert client.get(f"{url}?table=sales.orders&q=amo", headers=admin).json()["total"] == 1
    assert client.get(f"{url}?table=nope", headers=admin).status_code == 404
    product = next(c for c in dp["contracts"] if c["kind"] == "PRODUCT")
    assert client.get(f"/api/data-products/{dp['id']}/contracts/{product['id']}/columns?table=x",
                      headers=admin).status_code == 404
    assert client.get(f"{url}?table=sales.orders", headers=login("analyst")).status_code == 403


def test_a_ports_tables_come_a_page_at_a_time(client, login):
    admin = login("admin")
    dp = _create(client, admin)
    url = f"/api/data-products/{dp['id']}/tables"
    got = client.get(f"{url}?kind=OUTPUT", headers=admin)
    assert got.status_code == 200, got.text
    got = got.json()
    assert got["total"] == 2
    assert [(t["physical_name"], t["columns"]) for t in got["items"]] == [("sales.customers", 1), ("sales.orders", 2)]
    out = next(c for c in dp["contracts"] if c["kind"] == "OUTPUT")
    assert {t["file_id"] for t in got["items"]} == {out["id"]}
    got = client.get(f"{url}?kind=OUTPUT&sort=columns&dir=desc", headers=admin).json()
    assert [t["physical_name"] for t in got["items"]] == ["sales.orders", "sales.customers"]
    assert client.get(f"{url}?kind=OUTPUT&q=order", headers=admin).json()["total"] == 1
    assert all("description" in t for t in got["items"])
    assert [t["physical_name"] for t in client.get(f"{url}?kind=INPUT", headers=admin).json()["items"]] == [
        "pos.receipts"]
    assert client.get(f"{url}?kind=PRODUCT", headers=admin).status_code == 422
    assert client.get(f"{url}?kind=INPUT", headers=login("analyst")).status_code == 403


def test_create_flattens_every_port_contracts_columns(client, login):
    admin = login("admin")
    dp = _create(client, admin)
    with new_session() as db:
        rows = db.execute(select(DpPort.kind, DcTableColumn.physical_name, DcTableColumn.position,
                                 DcTableColumn.name, DcTableColumn.physical_type, DcTableColumn.required)
                          .join(DpPort, DpPort.contract_id == DcTableColumn.contract_id)
                          .where(DpPort.dp_id == uuid.UUID(dp["id"]))
                          .order_by(DpPort.kind, DcTableColumn.physical_name, DcTableColumn.position)).all()
    assert [tuple(r) for r in rows] == [
        ("INPUT", "pos.receipts", 0, "receipt_id", None, False),
        ("OUTPUT", "sales.customers", 0, "customer_id", "BIGINT", False),
        ("OUTPUT", "sales.orders", 0, "order_id", "BIGINT", True),
        ("OUTPUT", "sales.orders", 1, "amount", "DECIMAL(18, 2)", False)]


def test_module_is_in_the_navigation_for_everyone(client, login):
    for who in ("admin", "analyst"):
        modules = client.get("/api/me/access", headers=login(who)).json()["modules"]
        assert any(m["code"] == "DATA_PRODUCTS" and m["name"] == "Product Dashboard" for m in modules)


def test_domains_are_created_by_administrators_and_unique(client, login):
    admin, analyst = login("admin"), login("analyst")
    d = _domain(client, admin)
    assert d["name"] == "Sales" and d["products"] == 0
    assert client.post("/api/business-domains", headers=admin, json={"name": " sales "}).status_code == 409
    assert client.post("/api/business-domains", headers=analyst, json={"name": "Risk"}).status_code == 403
    listed = client.get("/api/business-domains", headers=admin).json()
    assert [x["name"] for x in listed["items"]] == ["Sales"] and listed["can_create"] is True
    assert listed["stats"] == {"business_domains": 1, "products": 0, "updated_24h": 1}
    owners = client.get(f"/api/business-domains/{d['id']}/members", headers=admin).json()
    assert [(m["principal"], m["role"]) for m in owners["items"]] == [("admin", "OWNER")]  # its creator
    # Not shared with the analyst: they don't see it.
    listed = client.get("/api/business-domains", headers=analyst).json()
    assert listed["items"] == [] and listed["can_create"] is False
    assert client.get(f"/api/business-domains/{d['id']}", headers=analyst).status_code == 403


def test_domains_are_changed_and_deleted_by_administrators(client, login):
    admin, analyst = login("admin"), login("analyst")
    d = _domain(client, admin)
    _domain(client, admin, "Risk")
    url = f"/api/business-domains/{d['id']}"
    assert client.patch(url, headers=analyst, json={"name": "X"}).status_code == 403
    assert client.patch(url, headers=admin, json={"name": "risk"}).status_code == 409
    r = client.patch(url, headers=admin, json={"name": "Retail", "description": "Shops"})
    assert r.status_code == 200 and (r.json()["name"], r.json()["description"]) == ("Retail", "Shops")
    assert client.get(url, headers=admin).json()["name"] == "Retail"
    _create(client, admin, domain=d)
    empty = _domain(client, admin, "Empty")
    assert client.delete(f"/api/business-domains/{empty['id']}", headers=analyst).status_code == 403
    assert client.delete(f"/api/business-domains/{empty['id']}", headers=admin).status_code == 204
    assert client.get(f"/api/business-domains/{empty['id']}", headers=admin).status_code == 404
    names = [x["name"] for x in client.get("/api/business-domains?sort=products&dir=desc", headers=admin).json()["items"]]
    assert names[0] == "Retail" and "Empty" not in names
    # One with data products connected: they stay, only the connections go with it.
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get("/api/data-products", headers=admin).json()["total"] == 1


def test_create_reads_the_contracts_and_keeps_the_id(client, login):
    admin = login("admin")
    new_id = client.get("/api/data-products/new-id", headers=admin).json()["id"]
    dp = _create(client, admin, body={"id": new_id})
    assert dp["id"] == new_id and dp["tables"] == 2
    assert dp["contract_product_id"] == "retail-sales" and dp["contract_version"] == "1.2.0"
    assert dp["name"] == "Retail sales" and dp["description"] == "Orders and customers"  # from the product contract
    assert [(c["kind"], c["port_name"], c["contract_ref"], c["file_name"]) for c in dp["contracts"]] == [
        ("PRODUCT", "", "retail-sales", "product.yaml"), ("INPUT", "source", "pos-feed", "in0.yaml"),
        ("OUTPUT", "sales", "sales-contract", "out0.yml")]
    assert "data_products.manage" in dp["permissions"]
    r = client.get(f"/api/data-products/{new_id}/contracts/{dp['contracts'][2]['id']}", headers=admin)
    assert r.status_code == 200 and r.text == TABLES
    assert [(c["kind"], c["port_name"], c["name"], [t["name"] for t in c["tables"]]) for c in dp["data_contract"]] == [
        ("INPUT", "source", "pos-feed", ["receipts"]), ("OUTPUT", "sales", "", ["orders", "customers"])]
    listed = client.get("/api/data-products", headers=admin).json()
    assert listed["total"] == 1 and listed["stats"]["total"] == 1 and listed["can_create"] is True
    assert listed["business_domains"][0]["products"] == 1


OTHER_OUT = TABLES.replace("id: sales-contract", "id: other-contract")


@pytest.mark.parametrize("kw, message", [
    ({"approvals": ()}, "Upload the approval evidence"),
    ({"product": None}, "Upload the product contract"),
    ({"inputs": ()}, "contracts of the input ports"),
    ({"outputs": ()}, "contracts of the output ports"),
    ({"outputs": (TABLES.replace("DataContract", "Other"),)}, "isn't an Open Data Contract Standard file"),
    ({"outputs": (TABLES.replace("v3.0.2", "v2.2.0"),)}, "version 3"),
    ({"outputs": (OTHER_OUT,)}, "isn't the contract of any output port"),
    ({"outputs": (TABLES, OTHER_OUT)}, "isn't the contract of any output port"),
    ({"inputs": (TABLES,)}, "isn't the contract of any input port"),
    ({"product": PRODUCT.replace("inputPorts:\n", "inputPorts:\n  - name: other\n    contractId: missing\n")},
     "Upload the contract for input port other"),
    ({"product": PRODUCT.split("inputPorts:")[0] + "outputPorts:" + PRODUCT.split("outputPorts:")[1]}, "no input ports"),
    ({"outputs": (TABLES, TABLES)}, "are the same contract"),
    ({"product": "kind: [unclosed"}, "isn't valid YAML"),
    ({"outputs": (TABLES.replace("        physicalType: BIGINT\n", "", 1).replace("order_id", "amount", 1),)},
     "column amount twice"),
])
def test_wrong_input_creates_nothing(client, login, kw, message):
    admin = login("admin")
    d = _domain(client, admin)
    r = _post(client, admin, {"business_domain_id": d["id"]}, **kw)
    assert r.status_code == 422 and message in r.json()["detail"], r.text
    assert client.get("/api/data-products", headers=admin).json()["total"] == 0


def test_contracts_check_says_what_they_contain(client, login):
    admin = login("admin")
    files = [("product_contract", ("p.yaml", PRODUCT.encode())), ("input_contracts", ("i.yaml", INPUT.encode())),
             ("output_contracts", ("t.yaml", TABLES.encode()))]
    r = client.post("/api/data-products/contracts/check", headers=admin, files=files)
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["product_name"], body["product_version"], body["description"]) == ("Retail sales", "1.2.0",
                                                                                  "Orders and customers")
    assert [(x["kind"], x["port_name"], x["contract_id"], x["file_name"]) for x in body["ports"]] == [
        ("INPUT", "source", "pos-feed", "i.yaml"), ("OUTPUT", "sales", "sales-contract", "t.yaml")]
    assert body["ports"][1]["tables"][0]["columns"][1] == {"name": "amount", "type": "DECIMAL(18, 2)", "required": False}
    bad = [("product_contract", ("p.txt", PRODUCT.encode())), *files[1:]]
    assert "YAML file" in client.post("/api/data-products/contracts/check", headers=admin, files=bad).json()["detail"]


def test_only_administrators_create_and_others_see_only_what_is_shared(client, login):
    admin, analyst = login("admin"), login("analyst")
    d = _domain(client, admin)
    assert _post(client, analyst, {"business_domain_id": d["id"]}).status_code == 403
    dp = _create(client, admin, domain=d)
    assert client.get("/api/data-products", headers=analyst).json()["total"] == 0
    assert client.get(f"/api/data-products/{dp['id']}", headers=analyst).status_code == 403


def test_duplicate_name_and_reused_id_are_refused(client, login):
    admin = login("admin")
    d = _domain(client, admin)
    dp = _create(client, admin, domain=d)
    assert _post(client, admin, {"business_domain_id": d["id"]}).status_code == 409
    assert _post(client, admin, {"business_domain_id": d["id"], "id": dp["id"]}, product=named("Other")).status_code == 409
    other = _domain(client, admin, "Retail")
    assert _post(client, admin, {"business_domain_id": other["id"]}).status_code == 409  # names are unique across domains


def test_read_refuses_non_yaml_and_large_files():
    with pytest.raises(Exception, match="YAML file"):
        contracts.read("product contract", "a.json", b"{}")
    with pytest.raises(Exception, match="larger than"):
        contracts.read("product contract", "a.yaml", b"x" * (contracts.MAX_KB * 1024 + 1))


def _share(client, headers, url, lan_id, role):
    r = client.post(f"{url}/members", headers=headers, json={"people": [{"lan_id": lan_id}], "role": role})
    assert r.status_code == 201, r.text
    return r.json()[0]


def test_a_domain_is_shared_on_its_own(client, login):
    """Like a space and a knowledge base: a domain role gives nothing on the domain's data products."""
    admin, analyst, ben = login("admin"), login("analyst"), login("ben")
    d = _domain(client, admin)
    dp = _create(client, admin, domain=d)
    url = f"/api/business-domains/{d['id']}"
    g = _share(client, admin, url, "analyst", "VIEWER")

    seen = client.get("/api/business-domains", headers=analyst).json()["items"]
    assert [(x["name"], x["products"], x["permissions"]) for x in seen] == [("Sales", 1, ["data_products.view"])]
    got = client.get(f"{url}/products", headers=analyst).json()["items"]
    assert [(x["name"], x["can_open"]) for x in got] == [("Retail sales", False)]  # sees it's connected, can't open
    assert client.get(f"/api/data-products/{dp['id']}", headers=analyst).status_code == 403
    assert client.get("/api/data-products", headers=analyst).json()["total"] == 0
    assert client.patch(url, headers=analyst, json={"name": "X"}).status_code == 403
    assert client.get(f"{url}/members", headers=analyst).status_code == 403

    # As owner of the domain: changes and shares it, still nothing on its data products.
    r = client.patch(f"{url}/members/{g['id']}", headers=admin, json={"role": "OWNER"})
    assert r.status_code == 200 and r.json()["role"] == "OWNER"
    assert client.patch(url, headers=analyst, json={"description": "Shops"}).status_code == 200
    _share(client, analyst, url, "ben", "VIEWER")
    assert [x["name"] for x in client.get("/api/business-domains", headers=ben).json()["items"]] == ["Sales"]
    assert client.get(f"/api/data-products/{dp['id']}/members", headers=analyst).status_code == 403
    assert client.get(f"/api/data-products/{dp['id']}", headers=analyst).status_code == 403
    assert client.post("/api/business-domains", headers=analyst, json={"name": "Mine"}).status_code == 403
    assert _post(client, analyst, {"business_domain_id": d["id"], "name": "Other"}).status_code == 403


def test_a_domains_owners_connect_data_products_they_can_open(client, login):
    """Like a space and its knowledge bases: one data product may be connected to many domains, and
    connecting shares nothing."""
    admin, analyst = login("admin"), login("analyst")
    sales, risk = _domain(client, admin), _domain(client, admin, "Risk")
    dp = _create(client, admin, domain=sales)
    other = _create(client, admin, domain=sales, product=named("Other"))
    url = f"/api/business-domains/{risk['id']}/products"
    assert client.get(url, headers=admin).json()["total"] == 0
    cands = client.get(f"{url}/candidates", headers=admin).json()
    assert sorted(x["name"] for x in cands["items"]) == ["Other", "Retail sales"]

    # All or none: one that doesn't exist refuses the lot.
    assert client.post(url, headers=admin, json={"dp_ids": [dp["id"], str(uuid7())]}).status_code == 404
    assert client.get(url, headers=admin).json()["total"] == 0
    assert client.post(url, headers=admin, json={"dp_ids": [dp["id"], other["id"]]}).status_code == 204
    got = client.get(f"{url}?sort=name", headers=admin).json()
    assert [(x["name"], x["can_open"], x["connected_by"]) for x in got["items"]] == [
        ("Other", True, "admin"), ("Retail sales", True, "admin")]
    assert client.get(f"{url}/candidates", headers=admin).json()["total"] == 0
    assert client.post(url, headers=admin, json={"dp_ids": [dp["id"]]}).status_code == 409
    for d in (sales, risk):  # in both domains now
        assert client.get(f"/api/business-domains/{d['id']}", headers=admin).json()["products"] == 2

    # An owner of the domain connects only data products they can open.
    g = _share(client, admin, f"/api/business-domains/{risk['id']}", "analyst", "OWNER")
    assert g["role"] == "OWNER"
    assert client.get(f"{url}/candidates", headers=analyst).json()["total"] == 0
    assert client.delete(f"{url}/{dp['id']}", headers=analyst).status_code == 204
    assert client.post(url, headers=analyst, json={"dp_ids": [dp["id"]]}).status_code == 403
    _share(client, admin, f"/api/data-products/{dp['id']}", "analyst", "VIEWER")
    assert [x["name"] for x in client.get(f"{url}/candidates", headers=analyst).json()["items"]] == ["Retail sales"]
    assert client.post(url, headers=analyst, json={"dp_ids": [dp["id"]]}).status_code == 204
    assert client.delete(f"{url}/{dp['id']}", headers=login("ben")).status_code == 403
    assert client.delete(f"{url}/{str(uuid7())}", headers=admin).status_code == 404

    # Deleting a data product drops it from its domains.
    assert client.delete(f"/api/data-products/{other['id']}", headers=admin).status_code == 204
    assert [x["name"] for x in client.get(url, headers=admin).json()["items"]] == ["Retail sales"]


def test_a_data_product_is_shared_on_its_own(client, login):
    admin, analyst, ben = login("admin"), login("analyst"), login("ben")
    d = _domain(client, admin)
    dp = _create(client, admin, domain=d)
    url = f"/api/data-products/{dp['id']}"
    owners = client.get(f"{url}/members", headers=admin).json()
    assert owners["owners"] == 1 and owners["items"][0]["principal"] == "admin"
    candidates = client.get(f"{url}/members/candidates?type=USER", headers=admin).json()["items"]
    assert {"analyst", "ben"} <= {c["id"] for c in candidates} and "admin" not in {c["id"] for c in candidates}

    g = _share(client, admin, url, "analyst", "VIEWER")
    assert client.get(url, headers=analyst).json()["permissions"] == ["data_products.view"]
    # The domain shows (it holds a product they see), but the domain itself isn't shared with them.
    seen = client.get("/api/business-domains", headers=analyst).json()["items"]
    assert [(x["name"], x["products"], x["permissions"]) for x in seen] == [("Sales", 1, [])]
    assert client.get(f"{url}/members", headers=analyst).status_code == 403
    assert client.patch(f"/api/business-domains/{d['id']}", headers=analyst, json={"name": "X"}).status_code == 403

    client.patch(f"{url}/members/{g['id']}", headers=admin, json={"role": "OWNER"})
    ben_grant = _share(client, analyst, url, "ben", "VIEWER")
    assert client.get(url, headers=ben).status_code == 200
    r = client.post(f"{url}/members", headers=analyst, json={"people": [{"lan_id": "ben"}], "role": "OWNER"})
    assert r.status_code == 409
    assert client.delete(f"{url}/members/{ben_grant['id']}", headers=analyst).status_code == 204
    assert client.get(url, headers=ben).status_code == 403

    r = client.post(f"{url}/members", headers=admin, json={"people": [{"group": "EVERYONE"}], "role": "OWNER"})
    assert r.status_code == 422 and "viewer" in r.json()["detail"]


def test_the_last_owner_stays(client, login):
    admin = login("admin")
    d = _domain(client, admin)
    for url in (f"/api/business-domains/{d['id']}", f"/api/data-products/{_create(client, admin, domain=d)['id']}"):
        only = client.get(f"{url}/members", headers=admin).json()["items"][0]
        r = client.delete(f"{url}/members/{only['id']}", headers=admin)
        assert r.status_code == 409 and "at least one owner" in r.json()["detail"]
        assert client.patch(f"{url}/members/{only['id']}", headers=admin, json={"role": "VIEWER"}).status_code == 409


DETAILED = PRODUCT.replace("purpose: Orders and customers", "purpose: Card transactions and merchants.\n  usage: Fraud monitoring.").replace("outputPorts:", """domain: Payments
tenant: Group Retail Bank
tags: [cards, fraud]
authoritativeDefinitions:
  - type: businessDefinition
    url: https://wiki.example.com/cards
team:
  name: Payments Data
  members:
    - lanId: tanwl
      name: Tan Wei Ling
      role: owner
    - lanId: rajk
      role: steward
customProperties:
  - property: useCases
    value:
      - Fraud monitoring
      - Spend analytics
    description: What it's for.
outputPorts:""")

DESCRIBED = TABLES.replace("  - name: orders\n", "  - name: orders\n    description: One row per order.\n").replace(
    "      - name: order_id\n", "      - name: order_id\n        description: Unique id of the order.\n")


def test_the_page_shows_the_specification_and_data_contract_from_the_yaml(client, login):
    admin = login("admin")
    dp = _create(client, admin, product=DETAILED, outputs=(DESCRIBED,))
    assert dp["specification"] == {
        "name": "Retail sales", "version": "1.2.0", "status": "active", "domain": "Payments",
        "tenant": "Group Retail Bank", "tags": ["cards", "fraud"],
        "description": [{"label": "Purpose", "text": "Card transactions and merchants."},
                        {"label": "Usage", "text": "Fraud monitoring."}],
        "authoritative_definitions": [{"type": "businessDefinition", "url": "https://wiki.example.com/cards",
                                       "description": ""}],
        "input_ports": ["source"], "output_ports": ["sales"], "team_name": "Payments Data",
        "members": [{"lan_id": "tanwl", "name": "Tan Wei Ling", "role": "owner"},
                    {"lan_id": "rajk", "name": "rajk", "role": "steward"}],
        "custom_properties": [{"property": "useCases", "value": "Fraud monitoring, Spend analytics",
                               "description": "What it's for."}],
    }
    assert dp["data_contract"][1]["tables"] == [
        {"name": "orders", "physical_name": "sales.orders", "description": "One row per order.",
         "columns": [{"name": "order_id", "description": "Unique id of the order."}, {"name": "amount", "description": ""}]},
        {"name": "customers", "physical_name": "sales.customers", "description": "",
         "columns": [{"name": "customer_id", "description": ""}]},
    ]
    plain = _create(client, admin, domain=_domain(client, admin, "Risk"), outputs=(DESCRIBED,),
                    product=named("Plain"))  # none of them in the contract
    spec = plain["specification"]
    assert spec["name"] == "Plain" and spec["output_ports"] == ["sales"] and spec["input_ports"] == ["source"]
    assert not any(spec[k] for k in ("domain", "tenant", "tags", "authoritative_definitions", "team_name", "members",
                                     "custom_properties"))


def test_the_specification_never_refuses_odd_values():
    from app.data_products.contracts import specification
    s = specification("kind: DataProduct\ndescription: Plain text\ntags: one\nteam:\n  - {lanId: a, role: Owner}\n  - {username: b, role: Viewer}\n"
                      "customProperties:\n  - {property: p, value: {a: 1, b: [x, y]}}\n  - nonsense\n"
                      "inputPorts: nonsense\n")
    assert s.description == (("Description", "Plain text"),) and s.tags == ("one",)
    assert [m.lan_id for m in s.members] == ["a", ""] and s.input_ports == ()  # username isn't read
    assert [(p.property, p.value) for p in s.custom_properties] == [("p", "a: 1; b: x, y")]
    assert specification(": not yaml: [") == specification("- a list") == specification("")


def test_owners_change_and_delete_a_data_product(client, login):
    admin, analyst = login("admin"), login("analyst")
    d = _domain(client, admin)
    dp = _create(client, admin, domain=d)
    other = _create(client, admin, domain=d, product=named("Other"))
    url = f"/api/data-products/{dp['id']}"
    assert client.patch(url, headers=analyst, json={"name": "X"}).status_code == 403
    assert client.patch(url, headers=admin, json={"name": "other"}).status_code == 409
    r = client.patch(url, headers=admin, json={"name": "Retail", "description": "Shops"})
    assert r.status_code == 200 and (r.json()["name"], r.json()["description"]) == ("Retail", "Shops")
    client.post(f"{url}/members", headers=admin, json={"people": [{"lan_id": "analyst"}], "role": "OWNER"})
    assert client.patch(url, headers=analyst, json={"description": "Mine"}).status_code == 200
    assert client.delete(url, headers=analyst).status_code == 204
    assert client.get(url, headers=admin).status_code == 404
    assert [x["id"] for x in client.get("/api/data-products", headers=admin).json()["items"]] == [other["id"]]


def test_create_keeps_each_data_contract_and_its_quality_rules(client, login):
    admin = login("admin")
    dp = _create(client, admin, outputs=(CHECKED,))
    with new_session() as db:
        heads = db.execute(select(DpPort.kind, DpPort.port_name, DcOdcs.odcs_id,
                                  DcOdcs.name, DcOdcs.version, DcOdcs.status,
                                  DcOdcs.domain, DcOdcs.tenant, DcOdcs.api_version)
                           .join(DcOdcs, DcOdcs.id == DpPort.contract_id)
                           .where(DpPort.dp_id == uuid.UUID(dp["id"])).order_by(DpPort.kind)).all()
        ids = set(db.scalars(select(DpPort.contract_id).where(DpPort.dp_id == uuid.UUID(dp["id"]))))
        rules = db.scalars(select(DcQualityRule).where(DcQualityRule.contract_id.in_(ids))
                           .order_by(DcQualityRule.position)).all()
        files = db.scalars(select(DpOdps.file_name).where(DpOdps.dp_id == uuid.UUID(dp["id"]))).all()
    assert files == ["product.yaml"]  # the product contract only: port contracts are data contracts, on their own
    assert [tuple(h) for h in heads] == [
        ("INPUT", "source", "pos-feed", "pos-feed", "2.0.0", "", "", "", "v3.1.0"),
        ("OUTPUT", "sales", "sales-contract", "sales", "1.1.0", "active", "Sales", "retail", "v3.1.0")]
    assert all(r.contract_id in ids for r in rules)
    assert [(r.physical_name, r.column_name, r.position, r.type, r.metric, r.operator, r.threshold) for r in rules] == [
        ("sales.orders", None, 0, "library", "rowCount", "mustBeGreaterThan", 0),
        ("sales.orders", None, 1, "sql", None, "mustBeLessOrEqualTo", 24),
        ("sales.orders", "order_id", 2, "library", "duplicateValues", "mustBe", 0),
        ("sales.orders", "status", 3, "library", "invalidValues", "mustBeBetween", [0, 5]),  # `rule`, as in ODCS 3.0
        ("sales.orders", "status", 4, "text", None, None, None)]
    first, sql, _, valid, text = rules
    assert (first.name, first.dimension, first.severity, first.schedule, first.scheduler) == (
        "Has rows", "completeness", "error", "0 6 * * *", "cron")
    assert sql.query == "SELECT MAX(order_ts) FROM ${object}" and sql.unit == "hours"
    assert valid.arguments == {"validValues": ["OPEN", "PAID"]} and valid.definition["rule"] == "invalidValues"
    assert text.description == "Checked by hand every quarter." and text.arguments is None


@pytest.mark.parametrize("rule, message", [
    ("- {metric: rowCount}", "has no threshold"),
    ("- {metric: rowCount, mustBe: 0, mustBeLessThan: 3}", "give one threshold"),
    ("- {metric: rowCount, mustBe: lots}", "mustBe must be a number"),
    ("- {metric: rowCount, mustBeBetween: [5, 1]}", "two numbers, low then high"),
    ("- {metric: freshness, mustBe: 0}", "has metric freshness"),
    ("- {mustBe: 0}", "has no metric"),
    ("- {type: sql, mustBe: 0}", "SQL rule without a query"),
    ("- {type: custom}", "custom rule without an engine"),
    ("- {type: magic}", "has type magic"),
    ("- {name: Fresh, metric: rowCount, mustBe: 1, dimension: speed}", "Quality rule 'Fresh' on table orders"),
    ("nonsense", "must be a list of rules"),
])
def test_a_quality_rule_that_cant_be_checked_is_refused(client, login, rule, message):
    admin = login("admin")
    bad = CHECKED.replace("""    quality:
      - name: Has rows""", "    quality:\n" + "\n".join("      " + line for line in rule.split("\n")) + "\n    old:\n      - name: Has rows"
                          if rule.startswith("-") else f"    quality: {rule}\n    old:\n      - name: Has rows")
    r = _post(client, admin, {}, outputs=(bad,))
    assert r.status_code == 422 and message in r.json()["detail"], r.text


def test_a_data_contract_is_stored_once_and_used_by_every_port_that_names_it(client, login):
    admin = login("admin")
    first = _create(client, admin, outputs=(CHECKED,))
    second = _create(client, admin, product=named("Second"), outputs=(CHECKED,), domain={"id": None})
    ids = lambda dp: [(c["kind"], c["id"]) for c in dp["data_contract"]]  # noqa: E731
    assert ids(first) == ids(second)
    with new_session() as db:
        assert db.scalar(select(func.count()).select_from(DcOdcs)) == 2
        assert db.scalar(select(func.count()).select_from(DpPort)) == 4
        assert db.scalar(select(func.count()).select_from(DcQualityRule)) == 5  # not one set per data product
    contract = next(c for c in second["contracts"] if c["kind"] == "OUTPUT")
    assert client.get(f"/api/data-products/{second['id']}/contracts/{contract['id']}", headers=admin).text == CHECKED

    changed = CHECKED.replace("Checked by hand every quarter.", "Checked by hand every month.")
    r = _post(client, admin, {}, product=named("Third"), outputs=(changed,))
    assert r.status_code == 409 and "sales-contract version 1.1.0 is already in the portal" in r.json()["detail"]
    newer = changed.replace("version: 1.1.0", "version: 1.2.0")
    third = _create(client, admin, product=named("Third"), outputs=(newer,), domain={"id": None})
    assert [c["version"] for c in third["data_contract"]] == ["2.0.0", "1.2.0"]
    assert third["data_contract"][1]["id"] != first["data_contract"][1]["id"]
