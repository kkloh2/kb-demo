"""The audit trail: every change and sign-in is recorded, and the table refuses changes."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from app.db.session import new_session


def test_sign_ins_and_changes_are_recorded(client, login):
    admin = login("admin")
    login("analyst")
    client.post("/api/users/analyst/deactivate", headers=admin)
    events = client.get("/api/audit?page_size=100", headers=admin).json()["items"]
    actions = [e["action"] for e in reversed(events)]
    # USER of Approvals, Document checker, Knowledge bases, Spaces and Data products to EVERYONE, then the bootstrap
    # admin joins the Admin group
    assert actions[:8] == ["grant.added"] * 6 + ["user.created", "group.member.added"]
    assert actions[-1] == "user.deactivated" and "user.signed_in" in actions
    assert events[0]["actor"] == "admin" and events[-1]["actor"] is None


def test_filters(client, login):
    admin = login("admin")
    login("analyst")
    assert {e["actor"] for e in client.get("/api/audit?lan_id=analyst&page_size=100", headers=admin).json()["items"]} == {"analyst"}
    assert {e["action"] for e in client.get("/api/audit?action=user.signed_in&page_size=100", headers=admin).json()["items"]} == {"user.signed_in"}


@pytest.mark.parametrize("sql", ["UPDATE audit_event SET action = 'x'", "DELETE FROM audit_event"])
def test_the_table_is_append_only(client, sql):
    with new_session() as db, pytest.raises(DatabaseError, match="append-only"):
        db.execute(text(sql))


def test_the_trail_is_paged_and_searched(client, login):
    admin = login("admin")
    for _ in range(4):
        login("analyst")  # enough events for two pages
    first = client.get("/api/audit?page_size=10", headers=admin).json()
    assert len(first["items"]) == 10 and first["total"] > 10 and "user.signed_in" in first["actions"]
    second = client.get("/api/audit?page_size=10&page=2", headers=admin).json()
    assert not {e["id"] for e in first["items"]} & {e["id"] for e in second["items"]}  # pages never overlap
    assert {e["actor"] for e in client.get("/api/audit?q=ANAL&page_size=100", headers=admin).json()["items"]} == {"analyst"}
    assert {e["actor"] for e in client.get("/api/audit?q=sys&page_size=100", headers=admin).json()["items"]} == {None}
    by_action = client.get("/api/audit?sort=action&dir=asc&page_size=100", headers=admin).json()["items"]
    assert [e["action"] for e in by_action] == sorted(e["action"] for e in by_action)
