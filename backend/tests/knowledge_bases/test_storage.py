"""Staging and storage paths (app/knowledge_bases/storage.py, copy.py): the sync writes only to a
knowledge base's staging path; copying to its storage base is a separate step (placeholders)."""

import uuid
from pathlib import Path

import pytest

from app.core.config import get_settings
from app.knowledge_bases import copy, storage
from tests.knowledge_bases.api import post_kb
from tests.knowledge_bases.test_knowledge_bases import LIBRARY_URL, _create, _scope, _sync, fake  # noqa: F401


def _roots():
    return storage.staging_roots()[0], storage.storage_roots()[0]


def _make(client, admin, fake, **paths):
    body = {"name": "Risk", "library_url": LIBRARY_URL, "scope": _scope(fake, ("+", "/Policies")), **paths}
    return post_kb(client, admin, body)


def _make_and_sync(client, admin, fake, **paths):
    kb = _make(client, admin, fake, **paths).json()
    _sync(client, admin, kb["id"])
    return kb


# --------------------------------------------------------------------------- defaults and the sync


def test_defaults_and_the_sync_writes_only_to_staging(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    staging_root, storage_root = _roots()
    assert kb["staging_path"] == f"{staging_root}/{kb['id']}" and kb["storage_base"] == f"{storage_root}/{kb['id']}"
    assert (Path(kb["staging_path"]) / "Policies" / "Credit.pdf").read_bytes() == b"credit v1"
    assert not Path(kb["storage_base"]).exists()  # storage is the downstream copy's business


def test_every_file_reports_its_location_in_storage(client, login, fake):
    admin = login("admin")
    base = f"s3://test-bucket/kb/risk-{uuid.uuid4().hex[:6]}"
    kb = _make_and_sync(client, admin, fake, storage_base=base + "/")  # a trailing "/" is tidied away
    assert kb["storage_base"] == base
    items = {i["path"]: i["location"] for i in client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"]}
    assert items["/Policies/Credit.pdf"] == f"{base}/Policies/Credit.pdf"
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"][0]
    report = client.get(f"/api/knowledge-bases/{kb['id']}/runs/{run['id']}?page_size=100", headers=admin).json()
    assert {i["location"] for i in report["items"]} >= {f"{base}/Policies/Credit.pdf"}
    listed = client.get("/api/knowledge-bases", headers=admin).json()
    assert listed["storage_roots"][1:] == ["s3://test-bucket/kb", "hdfs://namenode:8020/kb"]
    assert (listed["copy_mode"], listed["view_from"]) == ("manual", "staging")


# --------------------------------------------------------------------------- checks on the paths


@pytest.mark.parametrize("paths, message", [
    ({"staging_path": "relative/folder"}, "must be absolute"),
    ({"staging_path": "s3://test-bucket/kb/x"}, "must be a local folder"),
    ({"staging_path": "/etc/datahub"}, "must be inside one of"),
    ({"storage_base": "s3://other-bucket/kb/x"}, "must be inside one of"),
    ({"storage_base": "hdfs:///no-namenode"}, "needs a namenode"),
    ({"storage_base": "/tmp/../etc"}, "can't contain '..'"),
])
def test_paths_must_be_valid_and_under_an_allowed_root(client, login, fake, paths, message):
    r = _make(client, login("admin"), fake, **paths)
    assert r.status_code == 422 and message in r.json()["detail"], r.text


def test_no_two_knowledge_bases_share_or_nest_a_path(client, login, fake):
    admin = login("admin")
    staging_root, _ = _roots()
    assert _make(client, admin, fake, staging_path=f"{staging_root}/shared").status_code == 201
    for path in (f"{staging_root}/shared", f"{staging_root}/shared/inner"):
        r = _make(client, admin, fake, staging_path=path)
        assert r.status_code == 422 and "overlaps another knowledge base" in r.json()["detail"], path
    r = _make(client, admin, fake, staging_path=f"{staging_root}/elsewhere", storage_base="s3://test-bucket/kb/a")
    assert r.status_code == 201
    r = _make(client, admin, fake, staging_path=f"{staging_root}/third", storage_base="s3://test-bucket/kb/a/b")
    assert r.status_code == 422 and "storage location overlaps" in r.json()["detail"]  # inside the one above


# --------------------------------------------------------------------------- changing them


def test_only_platform_admins_change_the_paths(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    login("analyst")
    assert client.post(f"/api/nodes/{kb['node_id']}/grants", headers=admin,
                       json={"lan_id": "analyst", "role": "OWNER"}).status_code == 201
    owner = login("analyst")
    _, storage_root = _roots()
    r = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=owner, json={"storage_base": f"{storage_root}/moved"})
    assert r.status_code == 403 and "platform administrators" in r.json()["detail"]
    assert client.patch(f"/api/knowledge-bases/{kb['id']}", headers=owner, json={"description": "ok"}).status_code == 200
    r = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"storage_base": f"{storage_root}/moved"})
    assert r.status_code == 200 and r.json()["storage_base"] == f"{storage_root}/moved"
    audit = client.get("/api/audit?page_size=100", headers=admin).json()["items"]
    assert any(e["action"] == "kb.updated" and e["details"].get("storage_base") == f"{storage_root}/moved" for e in audit)


def test_a_new_staging_path_is_filled_by_the_next_sync(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    staging_root, _ = _roots()
    new = f"{staging_root}/renamed-{uuid.uuid4().hex[:6]}"
    assert client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"staging_path": new}).status_code == 200
    run = _sync(client, admin, kb["id"])
    assert run["modified"] >= 1 and (Path(new) / "Policies" / "Credit.pdf").read_bytes() == b"credit v1"


# --------------------------------------------------------------------------- copying to storage


def _copy_events(client, admin):
    return [e for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"] if e["action"] in ("kb.copied", "kb.copy_failed")]


def test_manual_copy_mode_never_copies_by_itself(client, login, fake):
    admin = login("admin")
    _create(client, admin, fake, ("+", "/Policies"))
    assert _copy_events(client, admin) == []


@pytest.mark.parametrize("base", ["", "s3://test-bucket/kb/after", "hdfs://namenode:8020/kb/after"])
def test_after_sync_copies_and_a_failed_copy_never_fails_the_sync(client, login, fake, monkeypatch, base):
    monkeypatch.setattr(get_settings(), "knowledge_base_copy_mode", "after_sync")
    admin = login("admin")
    kb = _make_and_sync(client, admin, fake, **({"storage_base": base} if base else {}))
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"][0]
    assert run["status"] == "SUCCEEDED"
    [event] = _copy_events(client, admin)
    assert event["action"] == "kb.copy_failed" and "isn't available yet" in event["details"]["error"]


def test_the_copy_command(client, login, fake, capsys):
    kb = _create(client, login("admin"), fake, ("+", "/Policies"))
    assert copy.main([kb["id"]]) == 1 and "isn't available yet" in capsys.readouterr().err
    assert copy.main(["not-an-id"]) == 2
    assert copy.main([]) == 2


# --------------------------------------------------------------------------- the file viewer


def test_the_viewer_reads_staging_or_storage(client, login, fake, monkeypatch):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    credit = next(i for i in client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"]
                  if i["path"] == "/Policies/Credit.pdf")
    url = f"/api/knowledge-bases/{kb['id']}/items/{credit['item_id']}/file"
    assert client.get(url, headers=admin).content == b"credit v1"  # default: staging
    monkeypatch.setattr(get_settings(), "knowledge_base_view_from", "storage")
    r = client.get(url, headers=admin)
    assert r.status_code == 409 and "isn't available yet" in r.json()["detail"]


# --------------------------------------------------------------------------- the path rules themselves


def test_normalising_and_overlap():
    assert storage.normalize("/data//kb/./x/") == "/data/kb/x"
    assert storage.normalize("s3://Bucket/kb/x/") == "s3://Bucket/kb/x"
    assert storage.normalize("hdfs://nn:8020/") == "hdfs://nn:8020"
    assert storage.overlaps("/a/b", "/a/b/c") and storage.overlaps("/a/b", "/a/b") and not storage.overlaps("/a/b", "/a/bc")
    assert storage.join("s3://b/kb", "/Policies/../x.pdf") == "s3://b/kb/Policies/x.pdf"
    assert storage.target_for("hdfs://nn:8020/x").kind == "hdfs" and storage.target_for("/x").kind == "local"
