"""Sharing a knowledge base (members.py): owners and platform admins share it with users and
managed groups as Owner or Viewer; anyone with access sees who else has it; never with EVERYONE;
never without an owner; every change audited (through app.users.access)."""

import pytest

from tests.knowledge_bases.test_knowledge_bases import _create, fake  # noqa: F401


@pytest.fixture
def kb(client, login, fake):
    admin = login("admin")
    for lan in ("analyst", "ben"):
        login(lan)  # they have Data Hub accounts once they've signed in
    return _create(client, admin, fake, ("+", "/Policies"), sync=False)


def _url(kb, rest=""):
    return f"/api/knowledge-bases/{kb['id']}/members{rest}"


def _members(client, headers, kb):
    return {(m["principal_type"], m["principal"]): m for m in client.get(_url(kb), headers=headers).json()}


def test_the_creator_is_the_first_owner(client, login, kb):
    admin = login("admin")
    [m] = client.get(_url(kb), headers=admin).json()
    assert (m["principal_type"], m["principal"], m["role"]) == ("USER", "admin", "OWNER")


def test_owners_share_and_the_new_member_can_open_it(client, login, kb):
    admin = login("admin")
    analyst = login("analyst")
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=analyst).status_code == 403
    r = client.post(_url(kb), headers=admin, json={"lan_id": "analyst", "role": "VIEWER"})
    assert r.status_code == 201 and (r.json()["principal_name"], r.json()["granted_by"]) == ("Alex Tan", "admin")
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=analyst).status_code == 200
    modules = [m["code"] for m in client.get("/api/me/access", headers=analyst).json()["modules"]]
    assert "KNOWLEDGE_BASES" in modules  # USER at the root comes with it
    # viewers see who has access, but can't change it
    assert set(_members(client, analyst, kb)) == {("USER", "admin"), ("USER", "analyst")}
    assert client.post(_url(kb), headers=analyst, json={"lan_id": "ben", "role": "VIEWER"}).status_code == 403
    assert client.get(_url(kb, "/candidates?q=b"), headers=analyst).status_code == 403
    assert client.post(_url(kb), headers=admin, json={"lan_id": "analyst", "role": "OWNER"}).status_code == 409


def test_sharing_with_a_group(client, login, kb):
    admin = login("admin")
    group = client.post("/api/groups", headers=admin, json={"name": "Risk managers", "owners": ["ben"]})
    assert group.status_code == 201
    code = group.json()["code"]
    r = client.post(_url(kb), headers=admin, json={"group": code.lower(), "role": "VIEWER"})  # any case
    assert r.status_code == 201 and (r.json()["principal_type"], r.json()["principal"]) == ("GROUP", code)
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=login("ben")).status_code == 200  # through the group
    r = client.post(_url(kb), headers=admin, json={"group": "EVERYONE", "role": "VIEWER"})
    assert r.status_code == 422 and "can't be shared with everyone" in r.json()["detail"]


def test_only_people_with_an_account_and_known_roles(client, login, kb):
    admin = login("admin")
    r = client.post(_url(kb), headers=admin, json={"lan_id": "nobody", "role": "VIEWER"})
    assert r.status_code == 404 and "sign in once first" in r.json()["detail"]
    r = client.post(_url(kb), headers=admin, json={"lan_id": "ben", "role": "ADMIN"})
    assert r.status_code == 422 and "Owner or Viewer" in r.json()["detail"]
    assert client.post(_url(kb), headers=admin, json={"role": "VIEWER"}).status_code == 422


def test_changing_roles_and_never_without_an_owner(client, login, kb):
    admin = login("admin")
    mine = _members(client, admin, kb)[("USER", "admin")]
    r = client.patch(_url(kb, f"/{mine['id']}"), headers=admin, json={"role": "VIEWER"})
    assert r.status_code == 409 and "at least one owner" in r.json()["detail"]
    assert client.delete(_url(kb, f"/{mine['id']}"), headers=admin).status_code == 409

    ben = client.post(_url(kb), headers=admin, json={"lan_id": "ben", "role": "VIEWER"}).json()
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

    actions = [e["action"] for e in client.get("/api/audit", headers=admin).json()]
    assert actions.count("grant.removed") >= 3 and "grant.added" in actions


def test_candidates_leave_out_who_already_has_access(client, login, kb):
    admin = login("admin")
    client.post("/api/groups", headers=admin, json={"name": "Analysts", "owners": ["analyst"]})
    found = {(c["type"], c["id"]) for c in client.get(_url(kb, "/candidates?q=a"), headers=admin).json()}
    assert ("USER", "analyst") in found and ("GROUP", "ANALYSTS") in found
    assert ("USER", "admin") not in found  # already the owner
    assert not any(c[1] == "EVERYONE" for c in found)
    client.post(_url(kb), headers=admin, json={"lan_id": "analyst", "role": "VIEWER"})
    found = {(c["type"], c["id"]) for c in client.get(_url(kb, "/candidates?q=a"), headers=admin).json()}
    assert ("USER", "analyst") not in found
