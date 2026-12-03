"""Approval evidence (approvals.py): required when a knowledge base is created, kept in the database
(never in staging or storage), viewable by whoever can view the knowledge base, added and removed
by its owners and platform administrators, never down to none, and audited."""

import hashlib
from pathlib import Path

import pytest

from app.knowledge_bases import approvals
from tests.knowledge_bases.api import APPROVAL, post_kb
from tests.knowledge_bases.test_knowledge_bases import LIBRARY_URL, _scope, fake  # noqa: F401

EMAIL = ("Approval email.msg", b"outlook message bytes", "application/octet-stream")


def _body(fake):
    return {"name": "Risk", "library_url": LIBRARY_URL, "scope": _scope(fake, ("+", "/Policies"))}


def _kbs(client, headers):
    return client.get("/api/knowledge-bases", headers=headers).json()["items"]


def test_evidence_is_required_to_create(client, login, fake):
    admin = login("admin")
    r = post_kb(client, admin, _body(fake), approvals=())
    assert r.status_code == 422 and "Upload the approval evidence" in r.json()["detail"]
    assert _kbs(client, admin) == []


@pytest.mark.parametrize("files, message", [
    ([("script.exe", b"MZ", "application/pdf")], "can't be used as approval evidence"),
    ([APPROVAL, ("notes.txt", b"x", "text/plain")], "can't be used as approval evidence"),
    ([("Empty.pdf", b"", "application/pdf")], "is empty"),
])
def test_wrong_files_refuse_the_whole_creation(client, login, fake, files, message):
    admin = login("admin")
    r = post_kb(client, admin, _body(fake), approvals=files)
    assert r.status_code == 422 and message in r.json()["detail"], r.text
    assert _kbs(client, admin) == []


def test_the_size_limit(client, login, fake, monkeypatch):
    monkeypatch.setattr(approvals, "MAX_MB", 1)
    admin = login("admin")
    r = post_kb(client, admin, _body(fake), approvals=[("Big.pdf", b"x" * (1024 * 1024 + 1), "application/pdf")])
    assert r.status_code == 422 and "larger than the 1 MB limit" in r.json()["detail"]


def test_settings_still_need_to_be_valid(client, login, fake):
    r = post_kb(client, login("admin"), {"name": "", "library_url": LIBRARY_URL, "scope": _scope(fake, ("+", "/Policies"))})
    assert r.status_code == 422


def test_evidence_is_kept_in_the_database_and_can_be_viewed(client, login, fake):
    admin = login("admin")
    r = post_kb(client, admin, _body(fake), approvals=[APPROVAL, EMAIL])
    assert r.status_code == 201, r.text
    kb = r.json()
    files = client.get(f"/api/knowledge-bases/{kb['id']}/approvals", headers=admin).json()
    assert {f["file_name"] for f in files} == {"Approval.pdf", "Approval email.msg"}
    pdf = next(f for f in files if f["file_name"] == "Approval.pdf")
    assert (pdf["size"], pdf["uploaded_by"], pdf["content_type"]) == (len(APPROVAL[1]), "admin", "application/pdf")
    assert pdf["sha256"] == hashlib.sha256(APPROVAL[1]).hexdigest()

    got = client.get(f"/api/knowledge-bases/{kb['id']}/approvals/{pdf['id']}/file", headers=admin)
    assert got.content == APPROVAL[1] and got.headers["content-type"] == "application/pdf"
    assert got.headers["x-content-type-options"] == "nosniff"
    msg = next(f for f in files if f["file_name"] == "Approval email.msg")
    assert msg["content_type"] == "application/vnd.ms-outlook"  # from the extension, not what the browser said

    for folder in (kb["staging_path"], kb["storage_base"]):  # never written to staging or storage
        assert not any(p.name.startswith("Approval") for p in Path(folder).rglob("*")) if Path(folder).exists() else True
    events = [e for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"] if e["action"] == "kb.approval_added"]
    assert [f["name"] for f in events[0]["details"]["files"]] == ["Approval.pdf", "Approval email.msg"]


def test_owners_add_and_remove_but_never_the_last(client, login, fake):
    admin = login("admin")
    kb = post_kb(client, admin, _body(fake)).json()
    url = f"/api/knowledge-bases/{kb['id']}/approvals"
    [only] = client.get(url, headers=admin).json()
    r = client.delete(f"{url}/{only['id']}", headers=admin)
    assert r.status_code == 409 and "at least one approval evidence file" in r.json()["detail"]

    r = client.post(url, headers=admin, files=[("files", EMAIL)])
    assert r.status_code == 201 and r.json()[0]["file_name"] == "Approval email.msg"
    assert client.delete(f"{url}/{only['id']}", headers=admin).status_code == 204
    assert [f["file_name"] for f in client.get(url, headers=admin).json()] == ["Approval email.msg"]
    assert client.get(f"{url}/{only['id']}/file", headers=admin).status_code == 404
    removed = [e for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"] if e["action"] == "kb.approval_removed"]
    assert removed[0]["details"]["file"]["name"] == "Approval.pdf"

    assert client.post(url, headers=admin).status_code == 422  # nothing to add


def test_who_may_do_what(client, login, fake):
    admin = login("admin")
    kb = post_kb(client, admin, _body(fake)).json()
    url = f"/api/knowledge-bases/{kb['id']}/approvals"
    login("analyst")
    login("ben")
    assert client.get(url, headers=login("analyst")).status_code == 403  # no access to the knowledge base
    for lan_id, role in (("analyst", "VIEWER"), ("ben", "OWNER")):
        assert client.post(f"/api/nodes/{kb['node_id']}/grants", headers=admin,
                           json={"lan_id": lan_id, "role": role}).status_code == 201
    viewer, owner = login("analyst"), login("ben")
    [only] = client.get(url, headers=viewer).json()
    assert client.get(f"{url}/{only['id']}/file", headers=viewer).status_code == 200  # viewers can look
    assert client.post(url, headers=viewer, files=[("files", EMAIL)]).status_code == 403  # but not change
    assert client.delete(f"{url}/{only['id']}", headers=viewer).status_code == 403
    assert client.post(url, headers=owner, files=[("files", EMAIL)]).status_code == 201  # owners can
