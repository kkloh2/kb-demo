"""The access check, grants, the navigation modules, the auto USER grant and the guards.

Most tests add a DEMO system with a level below its root (like a future Spaces), to exercise
what only such a system has: nodes below the root, and the USER role at the root.
"""

from datetime import timedelta

import pytest

from app.db.base import utcnow
from app.db.session import new_session, reset_database
from app.users import access, catalog, service
from app.users.catalog import ROOT, RoleDef, SystemDef
from app.users.models import HierarchyNode, NodeGrant

DEMO = SystemDef(
    code="DEMO", name="Demo", icon="box", nav_order=10,
    levels={ROOT: None, "ITEM": ROOT},
    permissions={"demo.use": "Open Demo", "demo.item.view": "View an item", "demo.item.edit": "Edit an item"},
    roles={
        ROOT: (RoleDef("USER", "User", "Can open Demo.", ("demo.use",)),),
        "ITEM": (RoleDef("VIEWER", "Viewer", "", ("demo.item.view",)),
                 RoleDef("EDITOR", "Editor", "", ("demo.item.view", "demo.item.edit"))),
    },
)


@pytest.fixture
def demo(client, monkeypatch):
    """The DEMO system plus two ITEM nodes. Returns {"root": id, "a": id, "b": id}."""
    monkeypatch.setattr(catalog, "SYSTEMS", [*catalog.SYSTEMS, DEMO])
    reset_database()
    with new_session() as db:
        root = access.root_node(db, "DEMO")
        a = HierarchyNode(system_code="DEMO", node_type="ITEM", parent_id=root.id, name="Item A")
        b = HierarchyNode(system_code="DEMO", node_type="ITEM", parent_id=root.id, name="Item B")
        db.add_all([a, b])
        db.commit()
        return {"root": root.id, "a": a.id, "b": b.id}


def _grant(client, admin, node, role, *, lan_id=None, group=None):
    body = {"role": role, **({"lan_id": lan_id} if lan_id else {"group": group})}
    return client.post(f"/api/nodes/{node}/grants", headers=admin, json=body)


def _perms(lan_id, node):
    with new_session() as db:
        return access.permissions_at(db, service.require_user(db, lan_id), node)


def _modules(client, headers):
    return [m["code"] for m in client.get("/api/me/access", headers=headers).json()["modules"]]


# --------------------------------------------------------------------------- the check


def test_a_role_on_a_node_gives_its_permissions_there_only(client, login, demo):
    admin = login("admin")
    login("analyst")
    assert _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst").status_code == 201
    assert _perms("analyst", demo["a"]) == {"demo.item.view"}
    assert _perms("analyst", demo["b"]) == frozenset()  # nothing is inherited or shared between nodes


def test_nothing_is_inherited_from_the_root(client, login, demo):
    admin = login("admin")
    login("analyst")
    _grant(client, admin, demo["root"], "USER", lan_id="analyst")
    assert _perms("analyst", demo["a"]) == frozenset()


def test_several_roles_on_one_node_combine(client, login, demo):
    admin = login("admin")
    login("analyst")
    _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst")
    assert _grant(client, admin, demo["a"], "EDITOR", lan_id="analyst").status_code == 201
    assert _perms("analyst", demo["a"]) == {"demo.item.view", "demo.item.edit"}
    assert _grant(client, admin, demo["a"], "EDITOR", lan_id="analyst").status_code == 409  # already held


def test_a_role_must_belong_to_the_nodes_level(client, login, demo):
    admin = login("admin")
    login("analyst")
    assert _grant(client, admin, demo["a"], "USER", lan_id="analyst").status_code == 422  # USER is a ROOT role
    assert _grant(client, admin, demo["a"], "ADMIN", lan_id="analyst").status_code == 422  # another system's
    assert client.post(f"/api/nodes/{demo['a']}/grants", headers=admin,
                       json={"role": "VIEWER", "lan_id": "analyst", "group": "EVERYONE"}).status_code == 422


def test_group_grants_count_for_members_and_follow_membership(client, login, demo):
    admin = login("admin")
    login("analyst")
    client.post("/api/groups", headers=admin, json={"name": "Risk Managers", "owners": ["admin"]})
    _grant(client, admin, demo["a"], "EDITOR", group="RISK_MANAGERS")
    assert _perms("analyst", demo["a"]) == frozenset()
    client.put("/api/groups/risk_managers/members/analyst", headers=admin, json={})
    assert _perms("analyst", demo["a"]) == {"demo.item.view", "demo.item.edit"}
    client.delete("/api/groups/risk_managers/members/analyst", headers=admin)
    assert _perms("analyst", demo["a"]) == frozenset()


def test_everyone_counts_for_every_active_user(client, login, demo):
    admin = login("admin")
    analyst = login("analyst")
    _grant(client, admin, demo["root"], "USER", group="EVERYONE")
    _grant(client, admin, demo["a"], "VIEWER", group="EVERYONE")
    assert _perms("analyst", demo["a"]) == {"demo.item.view"}
    assert _modules(client, analyst) == ["DEMO", "SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]
    client.post("/api/users/analyst/deactivate", headers=admin)
    assert _perms("analyst", demo["a"]) == frozenset()


def test_expired_grants_count_for_nothing(client, login, demo):
    admin = login("admin")
    login("analyst")
    gid = _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst").json()["id"]
    with new_session() as db:
        db.get(NodeGrant, gid).expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert _perms("analyst", demo["a"]) == frozenset()


def test_deleted_nodes_count_for_nothing(client, login, demo):
    admin = login("admin")
    login("analyst")
    _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst")
    with new_session() as db:
        db.get(HierarchyNode, demo["a"]).deleted_at = utcnow()
        db.commit()
    assert _perms("analyst", demo["a"]) == frozenset()
    assert client.get(f"/api/nodes/{demo['a']}/grants", headers=admin).status_code == 404


def test_a_change_applies_to_the_next_request_without_signing_in_again(client, login, demo):
    admin = login("admin")
    analyst = login("analyst")
    assert _modules(client, analyst) == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]  # open to everyone
    gid = _grant(client, admin, demo["root"], "USER", lan_id="analyst").json()["id"]
    assert _modules(client, analyst) == ["DEMO", "SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]  # same token
    client.delete(f"/api/nodes/{demo['root']}/grants/{gid}", headers=admin)
    assert _modules(client, analyst) == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]  # open to everyone


# --------------------------------------------------------------------------- navigation and the auto USER grant


def test_modules_are_in_navigation_order(client, login, demo):
    admin = login("admin")
    _grant(client, admin, demo["root"], "USER", lan_id="admin")
    assert _modules(client, admin) == ["DEMO", "SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER",
                                       "ADMINISTRATION"]  # nav_order 10, 10, 20, 22, 23, 30, 90 (ties by code)


def test_a_grant_below_the_root_adds_user_at_the_root(client, login, demo):
    admin = login("admin")
    analyst = login("analyst")
    _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst")
    assert _modules(client, analyst) == ["DEMO", "SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]
    root_grants = client.get(f"/api/nodes/{demo['root']}/grants", headers=admin).json()
    assert [(g["principal"], g["role"], g["source"], g["granted_by"]) for g in root_grants] == [
        ("analyst", "USER", "AUTO", "admin")]
    _grant(client, admin, demo["b"], "VIEWER", lan_id="analyst")  # already has USER: no second one
    assert len(client.get(f"/api/nodes/{demo['root']}/grants", headers=admin).json()) == 1


def test_the_auto_grant_goes_to_the_group_that_was_granted(client, login, demo):
    admin = login("admin")
    client.post("/api/groups", headers=admin, json={"name": "Risk Managers", "owners": ["admin"]})
    _grant(client, admin, demo["a"], "VIEWER", group="RISK_MANAGERS")
    root_grants = client.get(f"/api/nodes/{demo['root']}/grants", headers=admin).json()
    assert [(g["principal_type"], g["principal"], g["source"]) for g in root_grants] == [("GROUP", "RISK_MANAGERS", "AUTO")]


def test_removing_the_node_grant_keeps_the_auto_user_grant(client, login, demo):
    admin = login("admin")
    analyst = login("analyst")
    gid = _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst").json()["id"]
    client.delete(f"/api/nodes/{demo['a']}/grants/{gid}", headers=admin)
    assert _modules(client, analyst) == ["DEMO", "SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]


def test_the_auto_grant_is_audited(client, login, demo):
    admin = login("admin")
    login("analyst")
    _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst")
    events = client.get("/api/audit?action=system.user.auto_granted&page_size=100", headers=admin).json()["items"]
    assert len(events) == 1 and events[0]["details"]["because_of_node"] == demo["a"]


def test_me_access_lists_roles_and_permissions_per_node(client, login, demo):
    admin = login("admin")
    analyst = login("analyst")
    _grant(client, admin, demo["a"], "EDITOR", lan_id="analyst")
    nodes = {n["node_id"]: n for n in client.get("/api/me/access", headers=analyst).json()["nodes"]}
    assert nodes[demo["a"]]["roles"] == ["EDITOR"]
    assert nodes[demo["a"]]["permissions"] == ["demo.item.edit", "demo.item.view"]
    assert nodes[demo["root"]]["roles"] == ["USER"]


def test_admin_sees_where_a_users_access_comes_from(client, login, demo):
    admin = login("admin")
    login("analyst")
    client.post("/api/groups", headers=admin, json={"name": "Risk Managers", "owners": ["analyst"]})
    _grant(client, admin, demo["a"], "VIEWER", group="RISK_MANAGERS")
    _grant(client, admin, demo["b"], "EDITOR", group="EVERYONE")
    _grant(client, admin, demo["b"], "VIEWER", lan_id="analyst")
    a = client.get("/api/users/analyst/access", headers=admin).json()
    assert a["modules"] == ["DEMO", "SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]
    assert a["groups"] == [{"code": "RISK_MANAGERS", "name": "Risk Managers", "is_owner": True}]
    seen = {(g["node_name"], g["role"], g["via"], g["source"]) for g in a["grants"]}
    assert {("Item A", "VIEWER", "RISK_MANAGERS", "MANUAL"), ("Item B", "EDITOR", "EVERYONE", "MANUAL"),
            ("Item B", "VIEWER", "direct", "MANUAL"), ("Demo", "USER", "RISK_MANAGERS", "AUTO")} <= seen


# --------------------------------------------------------------------------- the last-administrator rule


def _admin_root(client, admin):
    return next(s for s in client.get("/api/systems", headers=admin).json() if s["code"] == "ADMINISTRATION")["root_node_id"]


def test_administrators_are_the_admin_group_and_there_is_no_admin_role(client, login):
    admin = login("admin")
    login("analyst")
    root = _admin_root(client, admin)
    assert client.get(f"/api/nodes/{root}/grants", headers=admin).json() == []  # nobody holds a role there
    r = _grant(client, admin, root, "ADMIN", lan_id="analyst")
    assert r.status_code == 422  # no such role any more: being an administrator is being in the group
    for system in ("KNOWLEDGE_BASES", "SPACES"):
        sroot = next(s for s in client.get("/api/systems", headers=admin).json() if s["code"] == system)["root_node_id"]
        assert _grant(client, admin, sroot, "ADMIN", lan_id="analyst").status_code == 422
    # Individual roles on a single item still work.
    space = client.post("/api/spaces", headers=admin, json={"name": "Ops"}).json()
    assert client.post(f"/api/spaces/{space['id']}/members", headers=admin,
                       json={"people": [{"lan_id": "analyst"}], "roles": ["OWNER"]}).status_code == 201


def test_the_last_administrator_stays(client, login):
    admin = login("admin")
    assert client.delete("/api/groups/ADMIN/members/admin", headers=admin).status_code == 409  # the only member
    assert client.post("/api/users/admin/deactivate", headers=admin).status_code == 409


def test_the_admin_group(client, login):
    """Built in: administrators of every system. Admins add and remove members (no owners); it keeps an
    active member, can't be renamed or deleted, and isn't shared (it sees everything already)."""
    admin = login("admin")
    login("analyst")
    assert _modules(client, admin) == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER", "ADMINISTRATION"]
    r = client.put("/api/groups/ADMIN/members/analyst", headers=admin, json={"is_owner": True})
    assert r.status_code == 200 and {m["lan_id"]: m["is_owner"] for m in r.json()["members"]} == {"admin": False, "analyst": False}
    analyst = login("analyst")
    assert _modules(client, analyst) == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER", "ADMINISTRATION"]
    assert client.get("/api/knowledge-bases", headers=analyst).json()["can_create"] is True
    assert client.get("/api/spaces", headers=analyst).json()["can_create"] is True
    assert client.delete("/api/groups/ADMIN/members/admin", headers=analyst).status_code == 204
    assert _modules(client, admin) == ["SPACES", "KNOWLEDGE_BASES", "DATA_PRODUCTS", "MARKETPLACE", "DOC_CHECKER"]  # straight away
    assert client.delete("/api/groups/ADMIN/members/analyst", headers=analyst).status_code == 409  # the last one
    assert client.patch("/api/groups/ADMIN", headers=analyst, json={"name": "Root"}).status_code == 409
    assert client.delete("/api/groups/ADMIN", headers=analyst).status_code == 409
    assert client.put("/api/groups/ADMIN/members/admin", headers=admin, json={"is_owner": False}).status_code == 403
    space = client.post("/api/spaces", headers=analyst, json={"name": "Ops"}).json()
    r = client.post(f"/api/spaces/{space['id']}/members", headers=analyst, json={"people": [{"group": "ADMIN"}], "roles": ["VIEWER"]})
    assert r.status_code == 422 and "already has access" in r.json()["detail"]


# --------------------------------------------------------------------------- guards


def test_guards_answer_401_403_404(client, login, demo):
    analyst = login("analyst")
    admin = login("admin")
    assert client.get(f"/api/nodes/{demo['a']}/grants").status_code == 401
    assert client.get(f"/api/nodes/{demo['a']}/grants", headers=analyst).status_code == 403
    assert client.get("/api/nodes/9999/grants", headers=admin).status_code == 404
    assert client.get("/api/audit", headers=analyst).status_code == 403
    assert client.get("/api/systems", headers=analyst).status_code == 403


def test_stacked_guards_combine_with_or(client, login, demo):
    from fastapi import APIRouter
    from fastapi.testclient import TestClient

    from app.main import app
    from app.users.authorization import Can, Param, Root

    router = APIRouter()

    @router.get("/api/test-guard/{node_id}")
    @Can("administration.use", at=Root("ADMINISTRATION"))
    @Can("demo.item.view", at=Param("node_id"))
    def guarded(node_id: int) -> dict:
        return {"ok": node_id}

    app.include_router(router)
    try:
        c = TestClient(app)
        admin = login("admin")
        analyst = login("analyst")
        _grant(client, admin, demo["a"], "VIEWER", lan_id="analyst")
        assert c.get(f"/api/test-guard/{demo['a']}", headers=admin).status_code == 200  # first guard
        assert c.get(f"/api/test-guard/{demo['a']}", headers=analyst).status_code == 200  # second guard
        assert c.get(f"/api/test-guard/{demo['b']}", headers=analyst).status_code == 403
        assert c.get("/api/test-guard/9999", headers=analyst).status_code == 404
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != "/api/test-guard/{node_id}"]


def test_a_guard_needs_the_parameter_it_reads():
    from app.users.authorization import Can, Param

    with pytest.raises(TypeError):
        @Can("x", at=Param("node_id"))
        def nope(other: int) -> None: ...


# --------------------------------------------------------------------------- the catalogue


def test_catalogue_mistakes_are_caught_at_start_up(monkeypatch):
    bad = SystemDef(code="BAD", name="Bad", icon="", nav_order=1, levels={ROOT: None, "ITEM": ROOT},
                    permissions={"bad.use": "Use"}, roles={ROOT: ()})  # no USER role for its ITEM nodes
    monkeypatch.setattr(catalog, "SYSTEMS", [*catalog.SYSTEMS, bad])
    with pytest.raises(ValueError, match="USER role"):
        catalog.validate()


def test_roles_cannot_carry_another_systems_permissions(monkeypatch):
    bad = SystemDef(code="BAD", name="Bad", icon="", nav_order=1, levels={ROOT: None},
                    permissions={"bad.use": "Use"}, roles={ROOT: (RoleDef("X", "X", "", ("users.manage",)),)})
    monkeypatch.setattr(catalog, "SYSTEMS", [*catalog.SYSTEMS, bad])
    with pytest.raises(ValueError, match="another system"):
        catalog.validate()


def test_roles_catalogue_is_listed(client, login):
    r = client.get("/api/roles", headers=login("admin")).json()
    roots = {(x["system"], x["code"]) for x in r["roles"] if x["node_type"] == "ROOT"}
    assert not any(code == "ADMIN" for _, code in roots)  # no ADMIN role: administrators are the Admin group
    assert ("SPACES", "USER") in roots and ("KNOWLEDGE_BASES", "USER") in roots
    assert len([p for p in r["permissions"] if p["system"] == "ADMINISTRATION"]) == 6  # use, users, groups, systems, audit, workflows
