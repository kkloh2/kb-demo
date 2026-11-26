"""User groups: administrators create them; their owners manage members; EVERYONE is built in."""

from app.db.session import new_session
from app.audit.models import AuditEvent


def _new_group(client, admin, name="Risk Managers", owners=("analyst",)):
    return client.post("/api/groups", headers=admin, json={"name": name, "owners": list(owners)})


def test_admin_creates_a_group_whose_owners_are_members(client, login):
    admin = login("admin")
    login("analyst")
    r = _new_group(client, admin)
    assert r.status_code == 201 and r.headers["Location"] == "/api/groups/RISK_MANAGERS"
    g = r.json()
    assert (g["code"], g["kind"], g["member_count"]) == ("RISK_MANAGERS", "MANAGED", 1)
    assert [(m["lan_id"], m["is_owner"]) for m in g["members"]] == [("analyst", True)]


def test_a_group_needs_an_owner_and_a_free_code(client, login):
    admin = login("admin")
    login("analyst")
    assert client.post("/api/groups", headers=admin, json={"name": "X", "owners": []}).status_code == 422
    _new_group(client, admin)
    assert _new_group(client, admin).status_code == 409
    assert client.post("/api/groups", headers=admin, json={"name": "Everyone", "owners": ["admin"]}).status_code == 409


def test_only_admins_create_and_delete_groups(client, login):
    admin = login("admin")
    analyst = login("analyst")
    assert _new_group(client, analyst).status_code == 403
    _new_group(client, admin)
    assert client.delete("/api/groups/risk_managers", headers=analyst).status_code == 403  # even its owner
    assert client.delete("/api/groups/risk_managers", headers=admin).status_code == 204


def test_owners_manage_members_and_owners(client, login):
    admin = login("admin")
    analyst = login("analyst")
    login("ben")
    _new_group(client, admin)
    r = client.put("/api/groups/risk_managers/members/ben", headers=analyst, json={})
    assert r.status_code == 200 and r.json()["member_count"] == 2
    assert client.put("/api/groups/risk_managers/members/ben", headers=analyst, json={"is_owner": True}).status_code == 200
    assert client.patch("/api/groups/risk_managers", headers=analyst, json={"name": "Risk Mgrs"}).json()["name"] == "Risk Mgrs"
    assert client.delete("/api/groups/risk_managers/members/analyst", headers=analyst).status_code == 204  # ben owns it now


def test_members_who_are_not_owners_cannot_change_the_group(client, login):
    admin = login("admin")
    login("analyst")
    ben = login("ben")
    _new_group(client, admin)
    client.put("/api/groups/risk_managers/members/ben", headers=admin, json={})
    assert client.put("/api/groups/risk_managers/members/admin", headers=ben, json={}).status_code == 403
    assert client.patch("/api/groups/risk_managers", headers=ben, json={"name": "Mine"}).status_code == 403


def test_the_last_owner_stays(client, login):
    admin = login("admin")
    analyst = login("analyst")
    _new_group(client, admin)
    assert client.delete("/api/groups/risk_managers/members/analyst", headers=analyst).status_code == 409
    assert client.put("/api/groups/risk_managers/members/analyst", headers=analyst,
                      json={"is_owner": False}).status_code == 409


def test_inactive_users_cannot_join_or_own(client, login):
    admin = login("admin")
    login("analyst")
    login("ben")
    client.post("/api/users/ben/deactivate", headers=admin)
    assert _new_group(client, admin, owners=("ben",)).status_code == 409
    _new_group(client, admin)
    assert client.put("/api/groups/risk_managers/members/ben", headers=admin, json={}).status_code == 409


def test_people_see_only_their_groups(client, login):
    admin = login("admin")
    login("analyst")
    ben = login("ben")
    _new_group(client, admin)
    _new_group(client, admin, name="Head of Risk Office", owners=("ben",))
    assert [g["code"] for g in client.get("/api/groups", headers=ben).json()] == ["EVERYONE", "HEAD_OF_RISK_OFFICE"]
    assert client.get("/api/groups/risk_managers", headers=ben).status_code == 404
    assert len(client.get("/api/groups", headers=admin).json()) == 3


def test_everyone_is_built_in(client, login):
    admin = login("admin")
    g = client.get("/api/groups/everyone", headers=admin).json()
    assert (g["kind"], g["member_count"], g["members"], g["can_manage"]) == ("EVERYONE", None, [], False)
    assert client.put("/api/groups/everyone/members/admin", headers=admin, json={}).status_code == 409
    assert client.delete("/api/groups/everyone", headers=admin).status_code == 409


def test_deleting_a_group_removes_its_grants_and_audits_them(client, login):
    admin = login("admin")
    login("analyst")
    _new_group(client, admin)
    root = next(s["root_node_id"] for s in client.get("/api/systems", headers=admin).json() if s["code"] == "ADMINISTRATION")
    client.post(f"/api/nodes/{root}/grants", headers=admin, json={"group": "RISK_MANAGERS", "role": "ADMIN"})
    assert client.delete("/api/groups/risk_managers", headers=admin).status_code == 204
    assert [g["principal"] for g in client.get(f"/api/nodes/{root}/grants", headers=admin).json()] == ["admin"]
    with new_session() as db:
        removed = db.query(AuditEvent).filter_by(action="grant.removed").one()
        assert removed.details["group_name"] == "Risk Managers" and removed.details["reason"] == "group_deleted"
