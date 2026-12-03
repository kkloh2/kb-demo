"""Spaces (app/spaces): spaces, sharing with several roles, documents, metadata and versions.
Approving is simulated here (_approve); tests/approvals covers submitting and deciding."""

import uuid

import pytest

from app.db.session import new_session
from app.spaces import metadata
from app.spaces.models import SpaceDocument
from app.spaces import versions


@pytest.fixture
def people(client, login):
    for lan in ("analyst", "ben"):
        login(lan)  # Enterprise Data & Knowledge Portal accounts exist once they've signed in
    return login("admin"), login("analyst"), login("ben")


def _space(client, admin, name="Credit policies", fields=(("Country", "Singapore"), ("Owner unit", "Risk"))):
    r = client.post("/api/spaces", headers=admin, json={"name": name, "description": "Policies for credit",
                                                       "metadata": [{"label": l, "value": v} for l, v in fields]})
    assert r.status_code == 201, r.text
    return r.json()


def _share(client, admin, space, lan_id, *roles):
    r = client.post(f"/api/spaces/{space['id']}/members", headers=admin, json={"people": [{"lan_id": lan_id}], "roles": list(roles)})
    assert r.status_code == 201, r.text


def _upload(client, headers, space, *files):
    """files: (path, bytes)"""
    return client.post(f"/api/spaces/{space['id']}/documents", headers=headers,
                       files=[("files", (p.rsplit("/", 1)[-1], data, "application/pdf")) for p, data in files],
                       data={"paths": [p for p, _ in files]})


def _docs(client, headers, space, view="all"):
    r = client.get(f"/api/spaces/{space['id']}/documents?view={view}&page_size=100", headers=headers)
    assert r.status_code == 200, r.text
    return {("/".join(x for x in (d["folder"], d["filename"]) if x)): d for d in r.json()["items"]}


def _approve(doc_id: str):
    """What an approval does (see app/spaces/approvals.on_decided): approve the latest version and
    lock its metadata."""
    with new_session() as db:
        doc = db.get(SpaceDocument, uuid.UUID(doc_id))
        doc.status, doc.approved_version = "approved", doc.version
        metadata.freeze(db, doc)
        versions.sync_head(db, doc)
        db.commit()


# --------------------------------------------------------------------------- spaces


def test_creating_a_space(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    assert (space["name"], space["access"]["roles"], space["access"]["manage"]) == ("Credit policies", ["OWNER"], True)
    assert [m["label"] for m in space["metadata"]] == ["Country", "Owner unit"]
    assert client.post("/api/spaces", headers=admin, json={"name": "credit  POLICIES"}).status_code == 409
    assert client.post("/api/spaces", headers=analyst, json={"name": "Mine"}).status_code == 403  # admins create
    assert client.get(f"/api/spaces/{space['id']}", headers=analyst).status_code == 403
    listed = client.get("/api/spaces", headers=admin).json()
    assert listed["can_create"] and [s["name"] for s in listed["items"]] == ["Credit policies"]
    assert listed["total"] == 1 and listed["stats"]["spaces"] == 1
    _space(client, admin, name="Market risk")
    found = client.get("/api/spaces?q=MARKET", headers=admin).json()
    assert ([x["name"] for x in found["items"]], found["total"], found["stats"]["spaces"]) == (["Market risk"], 1, 2)


def test_changing_and_deleting(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    r = client.patch(f"/api/spaces/{space['id']}", headers=admin, json={"name": "Credit", "description": "New"})
    assert (r.json()["name"], r.json()["description"], r.json()["updated_by"]) == ("Credit", "New", "admin")
    _share(client, admin, space, "analyst", "MAKER")
    assert client.patch(f"/api/spaces/{space['id']}", headers=analyst, json={"name": "X"}).status_code == 403
    assert client.delete(f"/api/spaces/{space['id']}", headers=admin).status_code == 204
    assert client.get(f"/api/spaces/{space['id']}", headers=admin).status_code == 404
    assert client.get("/api/spaces", headers=analyst).json()["items"] == []
    actions = [e["action"] for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"]]
    assert {"space.created", "space.updated", "space.deleted"} <= set(actions)


# --------------------------------------------------------------------------- sharing


def test_sharing_with_several_roles(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER", "CHECKER")
    got = client.get(f"/api/spaces/{space['id']}", headers=analyst).json()
    assert got["access"]["roles"] == ["MAKER", "CHECKER"] and got["access"]["upload"] and not got["access"]["manage"]
    assert client.get(f"/api/spaces/{space['id']}/members", headers=analyst).status_code == 403  # owners only
    members = {m["principal"]: m["roles"] for m in client.get(f"/api/spaces/{space['id']}/members", headers=admin).json()["items"]}
    assert members == {"admin": ["OWNER"], "analyst": ["MAKER", "CHECKER"]}
    r = client.put(f"/api/spaces/{space['id']}/members", headers=admin, json={"lan_id": "analyst", "roles": ["VIEWER"]})
    assert {m["principal"]: m["roles"] for m in r.json()}["analyst"] == ["VIEWER"]
    assert client.post(f"/api/spaces/{space['id']}/members", headers=admin,
                       json={"people": [{"lan_id": "analyst"}], "roles": ["MAKER"]}).status_code == 409  # already has access
    r = client.put(f"/api/spaces/{space['id']}/members", headers=admin, json={"lan_id": "admin", "roles": ["MAKER"]})
    assert r.status_code == 409 and "at least one owner" in r.json()["detail"]
    # Several at once, all or none: one that already has access stops the lot.
    r = client.post(f"/api/spaces/{space['id']}/members", headers=admin,
                    json={"people": [{"group": "EVERYONE"}, {"lan_id": "analyst"}], "roles": ["VIEWER"]})
    assert r.status_code == 409
    assert "EVERYONE" not in {m["principal"] for m in client.get(f"/api/spaces/{space['id']}/members", headers=admin).json()["items"]}
    page = client.get(f"/api/spaces/{space['id']}/members/candidates?q=everyone&page_size=10", headers=admin).json()
    assert page["total"] == 1 and page["items"][0]["id"] == "EVERYONE"
    assert "analyst" not in {c["id"] for c in client.get(f"/api/spaces/{space['id']}/members/candidates", headers=admin).json()["items"]}
    r = client.post(f"/api/spaces/{space['id']}/members", headers=admin, json={"people": [{"group": "EVERYONE"}], "roles": ["MAKER"]})
    assert r.status_code == 422 and "only be a viewer" in r.json()["detail"]
    r = client.post(f"/api/spaces/{space['id']}/members", headers=admin, json={"people": [{"group": "EVERYONE"}], "roles": ["VIEWER"]})
    assert r.status_code == 201  # public
    r = client.put(f"/api/spaces/{space['id']}/members", headers=admin, json={"group": "EVERYONE", "roles": ["VIEWER", "CHECKER"]})
    assert r.status_code == 422 and "only be a viewer" in r.json()["detail"]
    r = client.put(f"/api/spaces/{space['id']}/members", headers=admin, json={"group": "EVERYONE", "roles": []})
    assert "EVERYONE" not in {m["principal"] for m in r.json()}  # private again
    r = client.put(f"/api/spaces/{space['id']}/members", headers=admin, json={"lan_id": "analyst", "roles": []})
    assert "analyst" not in {m["principal"] for m in r.json()}  # stopped sharing
    assert client.get(f"/api/spaces/{space['id']}", headers=analyst).status_code == 403


# --------------------------------------------------------------------------- documents


def test_uploading_documents_and_folders(client, people):
    admin, analyst, ben = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    _share(client, admin, space, "ben", "VIEWER")
    r = _upload(client, analyst, space, ("Policy.pdf", b"policy v1"), ("Credit/2026/Limits.pdf", b"limits"))
    assert r.status_code == 201, r.text
    assert {d["outcome"] for d in r.json()} == {"new"} and {d["status"] for d in r.json()} == {"draft"}
    progress = _docs(client, analyst, space, "in_progress")
    assert set(progress) == {"Policy.pdf", "Credit/2026/Limits.pdf"}
    limits = progress["Credit/2026/Limits.pdf"]
    assert [(m["label"], m["value"], m["state"]) for m in limits["metadata"]] == [
        ("Country", "Singapore", "inherited"), ("Owner unit", "Risk", "inherited")]
    # viewers see published documents only: nothing yet
    assert _docs(client, ben, space, "in_progress") == {} and _docs(client, ben, space, "published") == {}
    assert client.get(f"/api/spaces/{space['id']}/documents/{limits['id']}", headers=ben).status_code == 404
    assert _upload(client, ben, space, ("X.pdf", b"x")).status_code == 403  # viewers can't upload
    f = client.get(f"/api/spaces/{space['id']}/documents/{limits['id']}/file", headers=analyst)
    assert f.content == b"limits" and f.headers["x-content-type-options"] == "nosniff"
    assert "space.document_downloaded" in [e["action"] for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"]]


@pytest.mark.parametrize("path, data, message", [
    ("script.exe", b"MZ", "can't be uploaded"),
    ("Empty.pdf", b"", "is empty"),
    ("../../etc/.hidden", b"x", "no name"),
])
def test_wrong_files_refuse_the_whole_upload(client, people, path, data, message):
    admin, *_ = people
    space = _space(client, admin)
    client.put(f"/api/spaces/{space['id']}/members", headers=admin, json={"lan_id": "admin", "roles": ["OWNER", "MAKER"]})
    r = _upload(client, admin, space, ("Fine.pdf", b"fine"), (path, data))
    assert r.status_code == 422 and message in r.json()["detail"], r.text
    assert _docs(client, admin, space) == {}


def test_folder_paths_cant_escape(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    r = _upload(client, analyst, space, ("../../Policies/./Credit.pdf", b"x"))
    assert r.status_code == 201 and (r.json()[0]["folder"], r.json()[0]["filename"]) == ("Policies", "Credit.pdf")


# --------------------------------------------------------------------------- metadata


def test_metadata_inherited_overridden_removed_and_own(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    doc = _upload(client, analyst, space, ("Policy.pdf", b"x")).json()[0]
    fields = {m["label"]: m["field_id"] for m in doc["metadata"]}
    r = client.put(f"/api/spaces/{space['id']}/documents/{doc['id']}/metadata", headers=analyst, json={
        "inherited": [{"field_id": fields["Country"], "state": "override", "value": "Malaysia"},
                      {"field_id": fields["Owner unit"], "state": "remove"}],
        "own": [{"label": "Reviewed", "value": "2026"}]})
    assert r.status_code == 200, r.text
    got = {m["label"]: (m["value"], m["state"], m["space_value"]) for m in r.json()["metadata"]}
    assert got == {"Country": ("Malaysia", "overridden", "Singapore"), "Owner unit": (None, "removed", "Risk"),
                   "Reviewed": ("2026", "own", None)}
    r = client.put(f"/api/spaces/{space['id']}/documents/{doc['id']}/metadata", headers=analyst,
                   json={"own": [{"label": "country", "value": "x"}]})
    assert r.status_code == 422 and "already one of the space's fields" in r.json()["detail"]

    # the owner changes the space's fields: drafts follow, except where the maker changed them
    client.put(f"/api/spaces/{space['id']}/metadata", headers=admin,
               json=[{"label": "Country", "value": "Indonesia"}, {"label": "Language", "value": "English"}])
    got = {m["label"]: (m["value"], m["state"]) for m in _docs(client, analyst, space)["Policy.pdf"]["metadata"]}
    assert got == {"Country": ("Malaysia", "overridden"), "Language": ("English", "inherited"),
                   "Reviewed": ("2026", "own")}  # "Owner unit" was removed by the maker and dropped from the space


def test_approved_documents_keep_their_metadata(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    doc = _upload(client, analyst, space, ("Policy.pdf", b"x")).json()[0]
    _approve(doc["id"])
    r = client.put(f"/api/spaces/{space['id']}/documents/{doc['id']}/metadata", headers=analyst, json={"own": []})
    assert r.status_code == 409
    client.put(f"/api/spaces/{space['id']}/metadata", headers=admin, json=[{"label": "Country", "value": "Japan"}])
    got = {m["label"]: m["value"] for m in _docs(client, analyst, space, "published")["Policy.pdf"]["metadata"]}
    assert got["Country"] == "Singapore"  # frozen at approval


# --------------------------------------------------------------------------- versions


def test_versions_published_while_a_new_one_is_worked_on(client, people):
    admin, analyst, ben = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    _share(client, admin, space, "ben", "VIEWER")
    doc = _upload(client, analyst, space, ("Policy.pdf", b"v1")).json()[0]
    assert _upload(client, analyst, space, ("Policy.pdf", b"v1 fixed")).json()[0]["outcome"] == "replaced"
    _approve(doc["id"])
    assert _docs(client, ben, space, "published")["Policy.pdf"]["version"] == 1

    r = _upload(client, analyst, space, ("Policy.pdf", b"v2"))
    assert (r.json()[0]["outcome"], r.json()[0]["version"], r.json()[0]["status"]) == ("version", 2, "draft")
    # viewers still see version 1; makers see version 2 in progress and version 1 published
    seen = _docs(client, ben, space, "published")["Policy.pdf"]
    assert (seen["version"], seen["latest"]) == (1, False)
    assert client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/file", headers=ben).content == b"v1 fixed"
    assert _docs(client, analyst, space, "in_progress")["Policy.pdf"]["version"] == 2
    vs = client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/versions", headers=analyst).json()
    assert [(v["number"], v["status"], v["approved"], v["latest"]) for v in vs] == [
        (2, "draft", False, True), (1, "approved", True, False)]
    assert client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/versions", headers=ben).status_code == 404

    # discard version 2: back to version 1, approved
    r = client.post(f"/api/spaces/{space['id']}/documents/{doc['id']}/discard-version", headers=analyst)
    assert (r.json()["version"], r.json()["status"]) == (1, "approved")
    # restore version 1 as a new draft (version 3: numbers are never reused)
    r = client.post(f"/api/spaces/{space['id']}/documents/{doc['id']}/versions/1/restore", headers=analyst)
    assert r.status_code == 409  # it's already the latest
    _upload(client, analyst, space, ("Policy.pdf", b"v3"))
    r = client.post(f"/api/spaces/{space['id']}/documents/{doc['id']}/versions/1/restore", headers=analyst)
    assert (r.json()["version"], r.json()["status"]) == (3, "draft")
    assert client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/file", headers=analyst).content == b"v1 fixed"


def test_deleting_documents_all_or_nothing(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    a, b = _upload(client, analyst, space, ("A.pdf", b"a"), ("B.pdf", b"b")).json()
    _approve(b["id"])
    r = client.post(f"/api/spaces/{space['id']}/documents/delete", headers=analyst, json={"ids": [a["id"], b["id"]]})
    assert r.status_code == 409 and "B.pdf is approved" in r.json()["detail"]
    assert set(_docs(client, analyst, space)) == {"A.pdf", "B.pdf"}
    assert client.post(f"/api/spaces/{space['id']}/documents/delete", headers=analyst,
                       json={"ids": [a["id"]]}).status_code == 204
    assert set(_docs(client, analyst, space)) == {"B.pdf"}


def test_counts_in_the_list(client, people):
    admin, analyst, ben = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    _share(client, admin, space, "ben", "VIEWER")
    a, _ = _upload(client, analyst, space, ("A.pdf", b"a"), ("B.pdf", b"b")).json()
    _approve(a["id"])
    mine = client.get("/api/spaces", headers=analyst).json()["items"][0]
    theirs = client.get("/api/spaces", headers=ben).json()["items"][0]
    assert (mine["published"], mine["in_progress"]) == (1, 1)
    assert (theirs["published"], theirs["in_progress"]) == (1, 0)


def test_documents_are_paged_browsed_and_filtered(client, people):
    admin, analyst, _ = people
    space = _space(client, admin)
    _share(client, admin, space, "analyst", "MAKER")
    names = [f"Policies/2026/p{i:02}.pdf" for i in range(12)] + ["Policies/readme.pdf", "top.pdf"]
    assert _upload(client, analyst, space, *[(n, b"x") for n in names]).status_code == 201
    for d in _docs(client, analyst, space).values():
        _approve(d["id"])
    url = f"/api/spaces/{space['id']}/documents?view=published"
    top = client.get(f"{url}&folder=", headers=analyst).json()  # browsing the top level
    assert ([d["filename"] for d in top["items"]], top["subfolders"]) == (["top.pdf"], ["Policies"])
    assert top["folders"] == ["Policies", "Policies/2026"]
    page = client.get(f"{url}&folder=Policies/2026&page_size=10&page=2", headers=analyst).json()
    assert (page["total"], [d["filename"] for d in page["items"]]) == (12, ["p10.pdf", "p11.pdf"])
    found = client.get(f"{url}&folder=Policies&q=readme", headers=analyst).json()  # searching ignores the folder
    assert ([d["filename"] for d in found["items"]], found["subfolders"]) == (["readme.pdf"], [])
    [country] = [f for f in top["facets"] if f["label"] == "Country"]
    assert country["values"] == [{"value": "Singapore", "count": 14}]
    assert client.get(f"{url}&meta=Country=Malaysia", headers=analyst).json()["total"] == 0
    assert client.get(f"{url}&meta=Country=Singapore&sort=name&dir=desc", headers=analyst).json()["items"][0]["filename"] == "top.pdf"
