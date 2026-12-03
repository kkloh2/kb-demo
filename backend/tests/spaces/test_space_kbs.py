"""Knowledge bases connected to a space (app/spaces/knowledge_bases.py): owners connect only ones they
can open; space members see them, but open one only with access to the knowledge base itself; one
knowledge base in many spaces; deleting it drops it from the list; everything audited. Also: a
Knowledge bases administrator sees and manages every knowledge base, like Spaces' administrators."""

import uuid

import pytest

from tests.knowledge_bases.test_knowledge_bases import _create, fake  # noqa: F401


@pytest.fixture
def setup(client, login, fake):
    """admin (platform admin of both) makes a knowledge base and a space; analyst owns the space; ben views it."""
    admin = login("admin")
    analyst, ben = login("analyst"), login("ben")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    space = client.post("/api/spaces", headers=admin, json={"name": "Credit policies"}).json()
    for lan, role in (("analyst", "OWNER"), ("ben", "VIEWER")):
        r = client.post(f"/api/spaces/{space['id']}/members", headers=admin, json={"people": [{"lan_id": lan}], "roles": [role]})
        assert r.status_code == 201, r.text
    return admin, analyst, ben, kb, space


def _url(space, rest=""):
    return f"/api/spaces/{space['id']}/knowledge-bases{rest}"


def _connected(client, headers, space):
    return {k["name"]: k for k in client.get(_url(space), headers=headers).json()["items"]}


def test_owners_connect_only_what_they_can_open(client, setup):
    admin, analyst, ben, kb, space = setup
    assert client.get(_url(space, "/candidates"), headers=analyst).json()["items"] == []  # analyst can't open it
    r = client.post(_url(space), headers=analyst, json={"kb_ids": [kb["id"]]})
    assert r.status_code == 403 and "you can open" in r.json()["detail"]
    assert client.post(_url(space), headers=ben, json={"kb_ids": [kb["id"]]}).status_code == 403  # a viewer

    client.post(f"/api/knowledge-bases/{kb['id']}/members", headers=admin, json={"people": [{"lan_id": "analyst"}], "role": "VIEWER"})
    page = client.get(_url(space, "/candidates?q=risk&sort=updated"), headers=analyst).json()
    [c] = page["items"]
    assert page["total"] == 1 and (c["kb_id"], c["name"]) == (kb["id"], "Risk policies")
    assert client.get(_url(space, "/candidates?q=nothing-like-it"), headers=analyst).json()["total"] == 0
    # All or none: one that can't be connected leaves the others unconnected too.
    r = client.post(_url(space), headers=analyst, json={"kb_ids": [kb["id"], str(uuid.uuid4())]})
    assert r.status_code == 404 and _connected(client, analyst, space) == {}
    assert client.post(_url(space), headers=analyst, json={"kb_ids": [kb["id"]]}).status_code == 204
    assert client.post(_url(space), headers=analyst, json={"kb_ids": [kb["id"]]}).status_code == 409  # already
    assert client.get(_url(space, "/candidates"), headers=analyst).json()["items"] == []  # nothing left to connect


def test_members_open_it_only_with_access_to_the_knowledge_base(client, setup):
    admin, analyst, ben, kb, space = setup
    assert client.post(_url(space), headers=admin, json={"kb_ids": [kb["id"]]}).status_code == 204
    k = _connected(client, ben, space)["Risk policies"]
    assert (k["can_open"], k["connected_by"], k["files"]) == (False, "admin", kb["files"]["ADDED"])
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=ben).status_code == 403  # nothing shared
    client.post(f"/api/knowledge-bases/{kb['id']}/members", headers=admin, json={"people": [{"lan_id": "ben"}], "role": "VIEWER"})
    assert _connected(client, ben, space)["Risk policies"]["can_open"] is True
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=ben).status_code == 200
    other = client.post("/api/spaces", headers=admin, json={"name": "Market policies"}).json()
    assert client.get(_url(other), headers=ben).status_code == 403  # not in that space


def test_one_knowledge_base_in_many_spaces_disconnect_and_delete(client, setup):
    admin, _, ben, kb, space = setup
    other = client.post("/api/spaces", headers=admin, json={"name": "Market policies"}).json()
    for s in (space, other):
        assert client.post(_url(s), headers=admin, json={"kb_ids": [kb["id"]]}).status_code == 204
    assert client.delete(_url(space, f"/{kb['id']}"), headers=ben).status_code == 403
    assert client.delete(_url(space, f"/{kb['id']}"), headers=admin).status_code == 204
    assert _connected(client, admin, space) == {} and "Risk policies" in _connected(client, admin, other)
    assert client.delete(_url(space, f"/{kb['id']}"), headers=admin).status_code == 404
    assert client.delete(f"/api/knowledge-bases/{kb['id']}", headers=admin).status_code == 204
    assert _connected(client, admin, other) == {}  # deleted: gone from the space too
    actions = [e["action"] for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"]]
    assert actions.count("space.kb_connected") == 2 and actions.count("space.kb_disconnected") == 1


def test_a_knowledge_bases_admin_sees_and_manages_every_one(client, setup):
    admin, analyst, ben, kb, _ = setup
    members = f"/api/knowledge-bases/{kb['id']}/members"
    client.post(members, headers=admin, json={"people": [{"lan_id": "ben"}], "role": "OWNER"})
    mine = next(m for m in client.get(members, headers=admin).json()["items"] if m["principal"] == "admin")
    assert client.delete(f"{members}/{mine['id']}", headers=admin).status_code == 204  # admin holds no role now
    [k] = client.get("/api/knowledge-bases", headers=admin).json()["items"]
    assert "knowledge_bases.manage" in k["permissions"]
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=admin).status_code == 200
    assert client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"description": "x"}).status_code == 200
    assert client.get("/api/knowledge-bases", headers=analyst).json()["items"] == []  # not shared with them
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=analyst).status_code == 403


def test_a_public_space_is_open_to_everyone(client, setup):
    admin, _, ben, _, _ = setup
    public = client.post("/api/spaces", headers=admin, json={"name": "Public policies"}).json()
    assert client.get(f"/api/spaces/{public['id']}", headers=ben).status_code == 403
    r = client.post(f"/api/spaces/{public['id']}/members", headers=admin, json={"people": [{"group": "EVERYONE"}], "roles": ["VIEWER"]})
    assert r.status_code == 201
    assert client.get(f"/api/spaces/{public['id']}", headers=ben).status_code == 200
    assert "Public policies" in [s["name"] for s in client.get("/api/spaces", headers=ben).json()["items"]]
