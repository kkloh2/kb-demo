"""Marketplace: owners publish spaces and business domains as versions the Admin group approves;
everyone browses the catalogs and asks for subscriptions, which the item's owners decide. A
subscription is a record only."""

import pytest

from tests.data_products.test_data_products import CHECKED, _create
from tests.data_products.test_monitoring import _run

M = "/api/marketplace"


@pytest.fixture
def sent(monkeypatch):
    """What notify() was asked to send: (lan_id, subject)."""
    out: list[tuple[str, str]] = []
    monkeypatch.setattr("app.marketplace.service.notify", lambda db, user, subject, message: out.append((user.lan_id, subject)))
    return out


def _space(client, admin, name="Credit policies", owner=None):
    space = client.post("/api/spaces", headers=admin, json={"name": name, "description": "Credit rules"}).json()
    if owner:
        r = client.post(f"/api/spaces/{space['id']}/members", headers=admin, json={"people": [{"lan_id": owner}], "roles": ["OWNER"]})
        assert r.status_code == 201, r.text
    return space


def _inbox(client, headers, kind):
    return [a for a in client.get("/api/approvals?page_size=100", headers=headers).json()["items"] if a["kind"] == kind]


def _decide(client, headers, kind, decision="approve", comment=""):
    task = _inbox(client, headers, kind)[0]
    r = client.post(f"/api/approvals/{task['id']}/decision", headers=headers, json={"decision": decision, "comment": comment})
    assert r.status_code == 204, r.text
    return task


def _publish(client, headers, kind, item_id, version, notes=""):
    return client.post(f"{M}/items/{kind}/{item_id}/versions", headers=headers, json={"version": version, "notes": notes})


def _catalog(client, headers, kind="KNOWLEDGE"):
    return client.get(f"{M}/catalog?kind={kind}", headers=headers).json()["items"]


def test_an_owner_publishes_versions_that_the_admin_group_approves(client, login, sent):
    admin, analyst, ben = login("admin"), login("analyst"), login("ben")
    space = _space(client, admin, owner="analyst")
    item = f"{M}/items/KNOWLEDGE/{space['id']}"
    assert client.get(item, headers=analyst).json()["status"] == "NEVER"
    assert _publish(client, ben, "KNOWLEDGE", space["id"], "1.0").status_code == 403  # owners only

    assert _publish(client, analyst, "KNOWLEDGE", space["id"], "1.0", "First release").status_code == 201
    assert _publish(client, analyst, "KNOWLEDGE", space["id"], "1.1").status_code == 409  # one waits already
    assert _catalog(client, ben) == []
    task = _decide(client, admin, "MARKETPLACE_PUBLISH")
    assert (task["title"], task["details"]["notes"]) == ("Credit policies 1.0", "First release")
    assert ("analyst", "Credit policies 1.0 is in the Marketplace") in sent

    listed = _catalog(client, ben)
    assert [(x["name"], x["version"], x["subscribers"], x["my_subscription"]) for x in listed] == [("Credit policies", "1.0", 0, None)]
    detail = client.get(f"{M}/catalog/{listed[0]['id']}", headers=ben).json()
    assert detail["owners"] == ["Alex Tan", "Portal Admin"] and detail["documents"] == 0 and [v["version"] for v in detail["versions"]] == ["1.0"]

    # A new version: re-approval, while 1.0 stays live; changes requested, then resubmitted.
    assert _publish(client, analyst, "KNOWLEDGE", space["id"], "1.0").status_code == 409  # that number exists
    assert _publish(client, analyst, "KNOWLEDGE", space["id"], "1.1", "Two more policies").status_code == 201
    _decide(client, admin, "MARKETPLACE_PUBLISH", "request_changes", "Say which policies")
    state = client.get(item, headers=analyst).json()
    assert (state["status"], state["live_version"]) == ("PUBLISHED", "1.0")
    assert (state["versions"][0]["status"], state["versions"][0]["comment"]) == ("CHANGES_REQUESTED", "Say which policies")
    assert _publish(client, analyst, "KNOWLEDGE", space["id"], "1.1", "Added the AML and KYC policies").status_code == 201
    assert _inbox(client, admin, "MARKETPLACE_PUBLISH")[0]["round"] == 2
    _decide(client, admin, "MARKETPLACE_PUBLISH")
    assert [x["version"] for x in _catalog(client, ben)] == ["1.1"]
    assert [v["status"] for v in client.get(item, headers=analyst).json()["versions"]] == ["APPROVED", "APPROVED"]


def test_owners_in_the_admin_group_may_approve_their_own_version(client, login):
    admin = login("admin")
    space = _space(client, admin)  # admin owns it
    assert _publish(client, admin, "KNOWLEDGE", space["id"], "1.0").status_code == 201
    _decide(client, admin, "MARKETPLACE_PUBLISH")
    assert [x["name"] for x in _catalog(client, admin)] == ["Credit policies"]


def test_subscriptions_are_decided_by_the_owners_and_end_when_unpublished(client, login, sent):
    admin, ben = login("admin"), login("ben")
    space = _space(client, admin)
    _publish(client, admin, "KNOWLEDGE", space["id"], "1.0")
    _decide(client, admin, "MARKETPLACE_PUBLISH")
    listing = _catalog(client, ben)[0]["id"]
    item = f"{M}/items/KNOWLEDGE/{space['id']}"

    r = client.post(f"{M}/catalog/{listing}/subscriptions", headers=ben, json={"reason": "Credit reviews"})
    assert r.status_code == 201 and r.json()["status"] == "PENDING"
    assert client.post(f"{M}/catalog/{listing}/subscriptions", headers=ben, json={"reason": "Again"}).status_code == 409
    task = _decide(client, admin, "MARKETPLACE_SUBSCRIPTION")
    assert task["details"]["reason"] == "Credit reviews" and task["title"].startswith("Credit policies: ")
    mine = client.get(f"{M}/subscriptions", headers=ben).json()["items"]
    assert [(m["name"], m["status"], m["version"]) for m in mine] == [("Credit policies", "APPROVED", "1.0")]
    assert _catalog(client, ben)[0]["subscribers"] == 1
    assert client.get(f"/api/spaces/{space['id']}", headers=ben).status_code in (403, 404)  # a record only: no access

    # Revoked, then asked again: changes requested, resubmitted, approved.
    sub = mine[0]["id"]
    assert client.post(f"{item}/subscribers/{sub}/revoke", headers=ben).status_code == 403  # owners only
    assert client.post(f"{item}/subscribers/{sub}/revoke", headers=admin).status_code == 204
    assert ("ben", "Your subscription to Credit policies was revoked") in sent
    again = client.post(f"{M}/catalog/{listing}/subscriptions", headers=ben, json={"reason": "Audit"}).json()["id"]
    _decide(client, admin, "MARKETPLACE_SUBSCRIPTION", "request_changes", "Which audit?")
    got = {m["id"]: m for m in client.get(f"{M}/subscriptions", headers=ben).json()["items"]}
    assert (got[again]["status"], got[again]["comment"]) == ("CHANGES_REQUESTED", "Which audit?")
    assert got[sub]["end_reason"] == "REVOKED"
    assert client.post(f"{M}/subscriptions/{again}/resubmit", headers=ben, json={"reason": "The 2027 credit audit"}).status_code == 200
    _decide(client, admin, "MARKETPLACE_SUBSCRIPTION")
    subs = client.get(f"{item}/subscribers", headers=admin).json()["items"]
    assert [(s["lan_id"], s["status"], s["reason"]) for s in subs] == [("ben", "APPROVED", "The 2027 credit audit"),
                                                                     ("ben", "ENDED", "Credit reviews")]

    # Unpublished: out of the catalog, and every subscription ends (subscribers are told).
    sent.clear()
    assert client.post(f"{item}/unpublish", headers=admin).status_code == 204
    assert _catalog(client, ben) == []
    assert client.get(f"{M}/catalog/{listing}", headers=ben).status_code == 404
    got = {m["id"]: m for m in client.get(f"{M}/subscriptions", headers=ben).json()["items"]}
    assert (got[again]["status"], got[again]["end_reason"]) == ("ENDED", "UNPUBLISHED")
    assert sent == [("ben", "Credit policies was unpublished")]
    assert client.post(f"{item}/unpublish", headers=admin).status_code == 409


def test_a_subscriber_cancels_their_request(client, login):
    admin, ben = login("admin"), login("ben")
    space = _space(client, admin)
    _publish(client, admin, "KNOWLEDGE", space["id"], "1.0")
    _decide(client, admin, "MARKETPLACE_PUBLISH")
    listing = _catalog(client, ben)[0]["id"]
    sub = client.post(f"{M}/catalog/{listing}/subscriptions", headers=ben, json={"reason": "Reviews"}).json()["id"]
    assert client.post(f"{M}/subscriptions/{sub}/cancel", headers=admin).status_code == 404  # not theirs
    assert client.post(f"{M}/subscriptions/{sub}/cancel", headers=ben).status_code == 204
    assert _inbox(client, admin, "MARKETPLACE_SUBSCRIPTION") == []
    assert client.get(f"{M}/subscriptions", headers=ben).json()["items"][0]["status"] == "CANCELLED"


def test_a_business_domain_lists_its_data_products_and_their_quality(client, login):
    admin, ben = login("admin"), login("ben")
    dp = _create(client, admin, outputs=(CHECKED,))
    domain = next(d for d in client.get("/api/business-domains", headers=admin).json()["items"])
    _run(dp["id"], 2, {"Has rows": "0 rows; must be more than 0"})  # 3 of 4 checks passed: 75%
    assert _publish(client, admin, "DATA", domain["id"], "2026.1").status_code == 201
    _decide(client, admin, "MARKETPLACE_PUBLISH")
    listed = _catalog(client, ben, "DATA")
    assert [(x["name"], x["version"], x["quality"]) for x in listed] == [(domain["name"], "2026.1", 75.0)]
    detail = client.get(f"{M}/catalog/{listed[0]['id']}", headers=ben).json()
    assert [(p["name"], p["tables"]) for p in detail["products"]] == [("Retail sales", 1)]
