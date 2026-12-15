"""Users: recorded at sign-in, bootstrap administrators, and deactivation (users are never deleted)."""

import pytest

from app.db.session import init_db, new_session
from app.users import access, catalog, service
from app.users.models import GroupMember, NodeGrant, User


def _user(lan_id: str) -> User:
    with new_session() as db:
        return db.query(User).filter_by(lan_id=lan_id).one()


def _is_admin(lan_id: str) -> bool:
    with new_session() as db:
        return _user(lan_id).id in access.active_admin_ids(db)


# --------------------------------------------------------------------------- sign-in


def test_first_sign_in_creates_the_user_from_the_directory(client):
    client.post("/api/auth/login", json={"username": "analyst", "password": "datahub123"})
    user = _user("analyst")
    assert (user.display_name, user.email, user.department, user.title, user.status) == (
        "Alex Tan", "alex.tan@datahub.local", "Risk Management", "Data Analyst", "ACTIVE",
    )
    assert user.last_login_at is not None


def test_details_are_refreshed_from_the_directory_at_sign_in(client, login, directory):
    login("analyst")
    directory.write_text(directory.read_text().replace("title: Data Analyst", "title: Senior Data Analyst"))
    login("analyst")
    assert _user("analyst").title == "Senior Data Analyst"


def test_signing_in_again_keeps_one_record(client, login):
    login("analyst")
    login(" Analyst ", "datahub123")
    with new_session() as db:
        assert db.query(User).filter_by(lan_id="analyst").count() == 1


def test_failed_sign_ins_create_nothing(client):
    client.post("/api/auth/login", json={"username": "nobody", "password": "x"})
    client.post("/api/auth/login", json={"username": "analyst", "password": "bad"})
    with new_session() as db:
        assert db.query(User).filter(User.lan_id != "admin").count() == 0  # admin is seeded


def test_an_email_someone_else_has_does_not_block_sign_in(client, login, directory):
    login("analyst")
    directory.write_text(directory.read_text().replace("ben.lim@datahub.local", "alex.tan@datahub.local"))
    login("ben")
    assert _user("ben").email is None and _user("analyst").email == "alex.tan@datahub.local"


def test_a_new_user_can_open_only_what_everyone_can(client, login):
    me = client.get("/api/me/access", headers=login("analyst")).json()
    assert [m["code"] for m in me["modules"]] == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]  # open to everyone (what's inside is shared per item)
    # Approvals is open to everyone too, but shown only to people who can decide something.
    assert sorted((n["system"], n["node_type"]) for n in me["nodes"]) == [("APPROVALS", "ROOT"), ("DATA_PRODUCTS", "ROOT"),
                                                                                 ("DOC_CHECKER", "ROOT"), ("KNOWLEDGE_BASES", "ROOT"),
                                                                                 ("MARKETPLACE", "ROOT"), ("SPACES", "ROOT")]


# --------------------------------------------------------------------------- bootstrap administrators


def test_bootstrap_admin_is_seeded_before_anyone_signs_in(client):
    admin = _user("admin")
    assert (admin.display_name, admin.email, admin.last_login_at) == ("admin", None, None)
    assert _is_admin("admin")
    with new_session() as db:
        assert {(g.system_code, g.role_code, g.source) for g in db.query(NodeGrant)} == {
            ("DOC_CHECKER", "USER", "BOOTSTRAP"), ("APPROVALS", "USER", "BOOTSTRAP"),
            ("KNOWLEDGE_BASES", "USER", "BOOTSTRAP"), ("SPACES", "USER", "BOOTSTRAP"),
            ("DATA_PRODUCTS", "USER", "BOOTSTRAP"), ("MARKETPLACE", "USER", "BOOTSTRAP")}  # to EVERYONE
        assert [u.lan_id for u, _ in service.members_of(db, access.admins_group(db))] == ["admin"]


def test_first_sign_in_fills_in_the_seeded_admin(client, login):
    login("admin")
    assert (_user("admin").display_name, _user("admin").email) == ("Portal Admin", "admin@datahub.local")


def test_admin_sees_administration_in_the_navigation(client, login):
    me = client.get("/api/me/access", headers=login("admin")).json()
    assert [m["code"] for m in me["modules"]] == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER", "ADMINISTRATION"]
    admin_node = next(n for n in me["nodes"] if n["system"] == "ADMINISTRATION")
    assert admin_node["roles"] == []  # no role: an administrator through the Admin group
    assert set(admin_node["permissions"]) == {p.value for p in catalog.P if not p.value.startswith(("knowledge_bases.", "doc_checker.", "spaces.", "approvals.", "data_products.", "marketplace."))}


def test_seeding_is_idempotent(client):
    init_db()
    init_db()
    with new_session() as db:
        # USER of Document checker, Approvals, Knowledge bases, Spaces, Data products and Marketplace to EVERYONE
        assert db.query(NodeGrant).count() == 6


def test_admin_comes_back_when_nobody_active_is_one(client, login):
    with new_session() as db:  # e.g. an administrator's grant was removed by hand in the database
        db.query(NodeGrant).delete()
        db.commit()
    init_db()  # a restart
    assert _is_admin("admin")


def test_bootstrap_does_nothing_while_the_admin_group_has_an_active_member(client, login):
    admin = login("admin")
    login("analyst")
    assert client.put("/api/groups/ADMIN/members/analyst", headers=admin, json={"is_owner": False}).status_code == 200
    analyst = login("analyst")
    assert client.delete("/api/groups/ADMIN/members/admin", headers=analyst).status_code == 204
    init_db()
    assert not _is_admin("admin") and _is_admin("analyst")


def test_every_bootstrap_lan_id_is_seeded(client, monkeypatch):
    from app.core.config import get_settings
    from app.users import seed

    with new_session() as db:
        db.query(GroupMember).delete()  # nobody in the Admin group
        db.commit()
    settings = get_settings().model_copy(update={"bootstrap_admins": ["admin", " Ops.Lead "]})
    monkeypatch.setattr(seed, "get_settings", lambda: settings)
    with new_session() as db:
        assert seed.seed_admins(db) == ["admin", "ops.lead"]
        db.commit()
    assert _is_admin("ops.lead") and _user("ops.lead").display_name == "ops.lead"


# --------------------------------------------------------------------------- managing users


def test_only_admins_manage_users(client, login):
    analyst = login("analyst")
    assert client.get("/api/users", headers=analyst).status_code == 403
    assert client.put("/api/users/x", headers=analyst, json={"display_name": "X"}).status_code == 405  # nobody adds users
    assert client.get("/api/users").status_code == 401


def test_users_come_only_from_signing_in(client, login):
    admin = login("admin")
    assert client.put("/api/users/new.person", headers=admin, json={"display_name": "New Person"}).status_code == 405
    assert client.get("/api/users/ben", headers=admin).status_code == 404  # not signed in yet
    login("ben")
    assert client.get("/api/users/ben", headers=admin).json()["display_name"] == "Ben Lim"


def test_deactivated_user_cannot_sign_in_and_their_sessions_end(client, login):
    admin = login("admin")
    analyst = login("analyst")
    r = client.post("/api/users/analyst/deactivate", headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "INACTIVE" and r.json()["deactivated_at"]
    assert client.get("/api/me/access", headers=analyst).status_code == 401
    r = client.post("/api/auth/login", json={"username": "analyst", "password": "datahub123"})
    assert r.status_code == 401 and "inactive" in r.json()["detail"]


def test_inactive_users_are_hidden_unless_asked_for(client, login):
    admin = login("admin")
    login("analyst")
    client.post("/api/users/analyst/deactivate", headers=admin)
    assert [u["lan_id"] for u in client.get("/api/users", headers=admin).json()["items"]] == ["admin"]
    assert client.get("/api/users?include_inactive=true", headers=admin).json()["total"] == 2


def test_users_are_paged_searched_and_sorted(client, login):
    admin = login("admin")
    for lan in ("analyst", "ben"):
        login(lan)
    page = client.get("/api/users?page_size=10&sort=name&dir=desc", headers=admin).json()
    assert ([u["display_name"] for u in page["items"]], page["total"], page["page"]) == (["Portal Admin", "Ben Lim", "Alex Tan"], 3, 1)
    assert [u["lan_id"] for u in client.get("/api/users?q=BE", headers=admin).json()["items"]] == ["ben"]  # LAN ID or name
    assert [u["lan_id"] for u in client.get("/api/users?q=alex", headers=admin).json()["items"]] == ["analyst"]
    assert client.get("/api/users?q=%25", headers=admin).json()["total"] == 0  # % is taken literally
    assert client.get("/api/users?page=2&page_size=10", headers=admin).json()["items"] == []
    assert client.get("/api/users?page_size=7", headers=admin).status_code == 422
    assert client.get("/api/users?sort=password", headers=admin).status_code == 422


def test_reactivated_user_gets_their_access_back(client, login):
    admin = login("admin")
    login("analyst")
    client.put("/api/groups/ADMIN/members/analyst", headers=admin, json={"is_owner": False})
    client.post("/api/users/analyst/deactivate", headers=admin)
    assert not _is_admin("analyst")  # kept, but counts for nothing
    client.post("/api/users/analyst/reactivate", headers=admin)
    assert _is_admin("analyst")
    assert [m["code"] for m in client.get("/api/me/access", headers=login("analyst")).json()["modules"]] == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER", "ADMINISTRATION"]


def test_you_cannot_deactivate_yourself_or_the_last_admin(client, login):
    admin = login("admin")
    assert client.post("/api/users/admin/deactivate", headers=admin).status_code == 409
    login("analyst")
    client.put("/api/groups/ADMIN/members/analyst", headers=admin, json={"is_owner": False})
    analyst = login("analyst")
    assert client.post("/api/users/admin/deactivate", headers=analyst).status_code == 200  # analyst is still one


def test_users_are_never_deleted(client, login):
    admin = login("admin")
    assert client.delete("/api/users/admin", headers=admin).status_code == 405
    with new_session() as db, pytest.raises(Exception):  # the database refuses it too while anything refers to them
        db.delete(db.query(User).filter_by(lan_id="admin").one())
        db.flush()



def test_old_admin_grants_are_removed_at_start_up(client, login):
    """A database from before the Admin group: ADMIN grants at the roots go (audited); individual
    roles on single items stay."""
    from app.audit.models import AuditEvent
    from app.users.models import GrantSource, HierarchyNode, Role

    admin = login("admin")
    space = client.post("/api/spaces", headers=admin, json={"name": "Ops"}).json()
    with new_session() as db:
        root = access.root_node(db, "SPACES")
        db.add(Role(system_code="SPACES", node_type="ROOT", code="ADMIN", name="Administrator", description=""))
        db.flush()
        db.add(NodeGrant(node_id=root.id, system_code="SPACES", node_type="ROOT", user_id=_user("admin").id,
                         role_code="ADMIN", source=GrantSource.BOOTSTRAP))
        db.commit()
    init_db()
    with new_session() as db:
        assert db.query(NodeGrant).filter_by(role_code="ADMIN").count() == 0
        assert db.query(Role).filter_by(code="ADMIN").count() == 0
        removed = db.query(AuditEvent).filter_by(action="grant.removed").one()
        assert (removed.details["user"], removed.details["reason"]) == ("admin", "admin_role_retired")
        node = db.query(HierarchyNode).filter_by(name="Ops").one()
        assert db.query(NodeGrant).filter_by(node_id=node.id, role_code="OWNER").count() == 1  # kept
    assert client.get(f"/api/spaces/{space['id']}", headers=admin).status_code == 200
