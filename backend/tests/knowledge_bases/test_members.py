"""Sharing a knowledge base (members.py): owners and platform admins share it with users and
managed groups (several at once, all or none) as Owner or Viewer, and EVERYONE as Viewer (public); only
they see who has access; never without an owner; every change audited (through app.users.access)."""

import pytest

from tests.knowledge_bases.test_knowledge_bases import _create, fake  # noqa: F401


@pytest.fixture
def kb(client, login, fake):
    admin = login("admin")
    for lan in ("analyst", "ben"):
        login(lan)  # they have Enterprise Data & Knowledge Portal accounts once they've signed in
    return _create(client, admin, fake, ("+", "/Policies"), sync=False)


def _url(kb, rest=""):
    return f"/api/knowledge-bases/{kb['id']}/members{rest}"


def _share(client, headers, kb, role, *people):
    """people: "lan_id" or ("group", code)."""
    body = [{"group": p[1]} if isinstance(p, tuple) else {"lan_id": p} for p in people]
    return client.post(_url(kb), headers=headers, json={"people": body, "role": role})


def _found(client, headers, kb, q):
    return {(c["type"], c["id"]) for c in client.get(_url(kb, f"/candidates?q={q}"), headers=headers).json()["items"]}


def _members(client, headers, kb):
    return {(m["principal_type"], m["principal"]): m for m in client.get(_url(kb), headers=headers).json()["items"]}


def test_the_creator_is_the_first_owner(client, login, kb):
    admin = login("admin")
    [m] = client.get(_url(kb), headers=admin).json()["items"]
    assert (m["principal_type"], m["principal"], m["role"]) == ("USER", "admin", "OWNER")


def test_owners_share_and_the_new_member_can_open_it(client, login, kb):
    admin = login("admin")
    analyst = login("analyst")
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=analyst).status_code == 403
    r = _share(client, admin, kb, "VIEWER", "analyst")
    assert r.status_code == 201 and [(m["principal_name"], m["granted_by"]) for m in r.json()] == [("Alex Tan", "admin")]
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=analyst).status_code == 200
    modules = [m["code"] for m in client.get("/api/me/access", headers=analyst).json()["modules"]]
    assert "KNOWLEDGE_BASES" in modules  # USER at the root comes with it
    # viewers don't see who has access, and can't change it
    assert set(_members(client, admin, kb)) == {("USER", "admin"), ("USER", "analyst")}
    assert client.get(_url(kb), headers=analyst).status_code == 403
    assert _share(client, analyst, kb, "VIEWER", "ben").status_code == 403
    assert client.get(_url(kb, "/candidates?q=b"), headers=analyst).status_code == 403
    assert _share(client, admin, kb, "OWNER", "analyst").status_code == 409


def test_sharing_with_a_group(client, login, kb):
    admin = login("admin")
    group = client.post("/api/groups", headers=admin, json={"name": "Risk managers", "owners": ["ben"]})
    assert group.status_code == 201
    code = group.json()["code"]
    r = _share(client, admin, kb, "VIEWER", ("group", code.lower()))  # any case
    assert r.status_code == 201 and [(m["principal_type"], m["principal"]) for m in r.json()] == [("GROUP", code)]
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=login("ben")).status_code == 200  # through the group
    # Everyone: public, but only as a viewer.
    r = _share(client, admin, kb, "OWNER", ("group", "EVERYONE"))
    assert r.status_code == 422 and "only be a viewer" in r.json()["detail"]
    r = _share(client, admin, kb, "VIEWER", ("group", "EVERYONE"))
    assert r.status_code == 201
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=login("analyst")).status_code == 200  # anyone
    r = client.patch(_url(kb, f"/{r.json()[0]['id']}"), headers=admin, json={"role": "OWNER"})
    assert r.status_code == 422 and "only be a viewer" in r.json()["detail"]


def test_only_people_with_an_account_and_known_roles(client, login, kb):
    admin = login("admin")
    r = _share(client, admin, kb, "VIEWER", "nobody")
    assert r.status_code == 404 and "sign in once first" in r.json()["detail"]
    r = _share(client, admin, kb, "ADMIN", "ben")
    assert r.status_code == 422 and "Owner or Viewer" in r.json()["detail"]
    assert client.post(_url(kb), headers=admin, json={"role": "VIEWER", "people": []}).status_code == 422
    assert client.post(_url(kb), headers=admin, json={"role": "VIEWER", "people": [{}]}).status_code == 422


def test_several_at_once_all_or_none(client, login, kb):
    admin = login("admin")
    r = _share(client, admin, kb, "VIEWER", "analyst", "nobody")  # one can't be added: nobody is
    assert r.status_code == 404
    assert set(_members(client, admin, kb)) == {("USER", "admin")}
    r = _share(client, admin, kb, "VIEWER", "analyst", "ben")
    assert r.status_code == 201 and {m["principal"] for m in r.json()} == {"analyst", "ben"}
    assert set(_members(client, admin, kb)) == {("USER", "admin"), ("USER", "analyst"), ("USER", "ben")}
    users = client.get(_url(kb, "?type=USER&role=VIEWER"), headers=admin).json()
    assert users["total"] == 2 and users["owners"] == 1


def test_changing_roles_and_never_without_an_owner(client, login, kb):
    admin = login("admin")
    mine = _members(client, admin, kb)[("USER", "admin")]
    r = client.patch(_url(kb, f"/{mine['id']}"), headers=admin, json={"role": "VIEWER"})
    assert r.status_code == 409 and "at least one owner" in r.json()["detail"]
    assert client.delete(_url(kb, f"/{mine['id']}"), headers=admin).status_code == 409

    [ben] = _share(client, admin, kb, "VIEWER", "ben").json()
    r = client.patch(_url(kb, f"/{ben['id']}"), headers=admin, json={"role": "OWNER"})
    assert r.status_code == 200 and r.json()["role"] == "OWNER"
    ben_owner = login("ben")
    # the new owner can now hand the knowledge base over: demote and remove the creator
    mine = _members(client, ben_owner, kb)[("USER", "admin")]
    assert client.patch(_url(kb, f"/{mine['id']}"), headers=ben_owner, json={"role": "VIEWER"}).status_code == 200
    mine = _members(client, ben_owner, kb)[("USER", "admin")]
    assert client.delete(_url(kb, f"/{mine['id']}"), headers=ben_owner).status_code == 204
    assert set(_members(client, ben_owner, kb)) == {("USER", "ben")}
    # admin is still a platform administrator: may still manage sharing, though no longer a member
    assert client.get(_url(kb, "/candidates?q=an"), headers=admin).status_code == 200

    actions = [e["action"] for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"]]
    assert actions.count("grant.removed") >= 3 and "grant.added" in actions


def test_candidates_leave_out_who_already_has_access(client, login, kb):
    admin = login("admin")
    client.post("/api/groups", headers=admin, json={"name": "Analysts", "owners": ["analyst"]})
    found = _found(client, admin, kb, "a")
    assert ("USER", "analyst") in found and ("GROUP", "ANALYSTS") in found
    assert ("USER", "admin") not in found  # already the owner
    everyone = client.get(_url(kb, "/candidates?q=every&type=GROUP"), headers=admin).json()["items"]
    assert [(c["id"], c["detail"]) for c in everyone] == [("EVERYONE", "All users")]  # can make it public
    only_users = client.get(_url(kb, "/candidates?type=USER"), headers=admin).json()["items"]
    assert only_users and all(c["type"] == "USER" for c in only_users)
    _share(client, admin, kb, "VIEWER", "analyst")
    assert ("USER", "analyst") not in _found(client, admin, kb, "a")
