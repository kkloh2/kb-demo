"""Knowledge bases with a local folder standing in for SharePoint (settings.sharepoint_mock_dir)."""

import os
import shutil

import pytest

from app.core.config import get_settings
from app.knowledge_bases import storage
from tests.knowledge_bases.api import post_kb

LINK = "https://test"


def _staged(kb_id, path):
    return storage.StagingArea(storage.default_paths(kb_id)[0]).path(path)


@pytest.fixture
def mock_dir(client, monkeypatch, tmp_path):
    shutil.rmtree(storage.staging_roots()[0], ignore_errors=True)
    root = tmp_path / "mock-sharepoint"
    (root / "Policies" / "Archive").mkdir(parents=True)
    (root / "Policies" / "Credit.pdf").write_bytes(b"credit")
    (root / "Policies" / "Archive" / "Old.pdf").write_bytes(b"old")
    (root / "Notes.txt").write_bytes(b"notes")
    (root / ".DS_Store").write_bytes(b"hidden")
    monkeypatch.setattr(get_settings(), "sharepoint_mock_dir", root)
    monkeypatch.setattr(get_settings(), "sharepoint_tenant_id", "")  # no sign-in is needed
    return root


def _browse(client, admin, item_id):
    return client.get("/api/knowledge-bases/browse", headers=admin, params={"drive_id": "mock", "item_id": item_id}).json()["items"]


def test_any_link_resolves_to_the_folder(client, login, mock_dir):
    admin = login("admin")
    lib = client.post("/api/knowledge-bases/resolve", headers=admin, json={"url": LINK}).json()
    assert (lib["site_name"], lib["library_name"], lib["root_item_id"]) == ("", "Library", "root")  # nothing guessed
    p = client.get("/api/knowledge-bases/preview", headers=admin, params={"drive_id": lib["drive_id"]}).json()
    assert (p["library_name"], p["folders"], p["files"]) == ("Library", 1, 1)
    top = _browse(client, admin, "root")
    assert [(e["name"], e["kind"]) for e in top] == [("Policies", "FOLDER"), ("Notes.txt", "FILE")]  # hidden files left out
    policies = _browse(client, admin, top[0]["item_id"])
    assert [e["name"] for e in policies] == ["Archive", "Credit.pdf"]
    assert client.get("/api/knowledge-bases", headers=admin).json()["mock"] is True


def test_only_https_test_validates(client, login, mock_dir):
    admin = login("admin")
    for url in ("https://test", "https://TEST/", "https://test/sites/x/Shared Documents"):
        assert client.post("/api/knowledge-bases/resolve", headers=admin, json={"url": url}).status_code == 200, url
    for url in ("not a link", "http://test", "https://contoso.sharepoint.com/sites/GroupRisk/Shared Documents",
                "https://test.example.com"):
        r = client.post("/api/knowledge-bases/resolve", headers=admin, json={"url": url})
        assert r.status_code == 422, url


def test_sync_copies_the_selection_and_follows_changes(client, login, mock_dir):
    admin = login("admin")
    policies = _browse(client, admin, "root")[0]
    archive = _browse(client, admin, policies["item_id"])[0]
    scope = [{"item_id": policies["item_id"], "kind": "FOLDER", "mode": "INCLUDE", "path": "/Policies"},
             {"item_id": archive["item_id"], "kind": "FOLDER", "mode": "EXCLUDE", "path": "/Policies/Archive"}]
    kb = post_kb(client, admin, {"name": "Risk", "library_url": LINK, "scope": scope}).json()
    client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=admin)
    kb = client.get(f"/api/knowledge-bases/{kb['id']}", headers=admin).json()
    assert kb["files"] == {"ADDED": 1}
    assert _staged(kb["id"], "/Policies/Credit.pdf").read_bytes() == b"credit"
    assert not _staged(kb["id"], "/Policies/Archive/Old.pdf").exists()

    (mock_dir / "Policies" / "Credit.pdf").write_bytes(b"credit, longer v2")
    (mock_dir / "Policies" / "Market.pdf").write_bytes(b"market")
    client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=admin)
    items = {i["path"]: i["status"] for i in client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"]}
    assert (items["/Policies/Credit.pdf"], items["/Policies/Market.pdf"]) == ("MODIFIED", "ADDED")

    os.rename(mock_dir / "Policies" / "Market.pdf", mock_dir / "Policies" / "Market 2026.pdf")  # same file, new name
    (mock_dir / "Policies" / "Credit.pdf").unlink()
    run = client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=admin) and \
        client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"][0]
    items = {i["path"]: i["status"] for i in client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"]}
    assert items["/Policies/Market 2026.pdf"] == "MODIFIED" and "/Policies/Market.pdf" not in items
    assert "/Policies/Credit.pdf" not in items and run["deleted"] == 1  # gone from SharePoint, gone from kb_item
    assert _staged(kb["id"], "/Policies/Market 2026.pdf").read_bytes() == b"market"


def test_a_missing_mock_folder_fails_the_sync_cleanly(client, login, mock_dir):
    admin = login("admin")
    top = _browse(client, admin, "root")
    kb = post_kb(client, admin, {
        "name": "Notes", "library_url": LINK,
        "scope": [{"item_id": top[1]["item_id"], "kind": "FILE", "mode": "INCLUDE", "path": "/Notes.txt"}]}).json()
    shutil.rmtree(mock_dir)
    client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=admin)
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"][0]
    assert run["status"] == "FAILED" and "doesn't exist" in run["error"]
