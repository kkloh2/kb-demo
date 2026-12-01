"""The audit trail: every change and sign-in is recorded, and the table refuses changes."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DatabaseError

from app.db.session import new_session


def test_sign_ins_and_changes_are_recorded(client, login):
    admin = login("admin")
    login("analyst")
    client.post("/api/users/analyst/deactivate", headers=admin)
    events = client.get("/api/audit", headers=admin).json()
    actions = [e["action"] for e in reversed(events)]
    assert actions[:3] == ["grant.added", "user.created", "grant.added"]  # Document checker to EVERYONE, then the bootstrap admin
    assert actions[-1] == "user.deactivated" and "user.signed_in" in actions
    assert events[0]["actor"] == "admin" and events[-1]["actor"] is None


def test_filters(client, login):
    admin = login("admin")
    login("analyst")
    assert {e["actor"] for e in client.get("/api/audit?lan_id=analyst", headers=admin).json()} == {"analyst"}
    assert {e["action"] for e in client.get("/api/audit?action=user.signed_in", headers=admin).json()} == {"user.signed_in"}


@pytest.mark.parametrize("sql", ["UPDATE audit_event SET action = 'x'", "DELETE FROM audit_event"])
def test_the_table_is_append_only(client, sql):
    with new_session() as db, pytest.raises(DatabaseError, match="append-only"):
        db.execute(text(sql))
