"""Knowledge bases with a local folder standing in for SharePoint (settings.sharepoint_mock_dir)."""

import os
import shutil

import pytest

from app.core.config import get_settings
from app.knowledge_bases import storage

LINK = "https://test"


@pytest.fixture
def mock_dir(client, monkeypatch, tmp_path):
    shutil.rmtree(get_settings().knowledge_base_dir, ignore_errors=True)
    root = tmp_path / "mock-sharepoint"
    (root / "Policies" / "Archive").mkdir(parents=True)
    (root / "Policies" / "Credit.pdf").write_bytes(b"credit")
    (root / "Policies" / "Archive" / "Old.pdf").write_bytes(b"old")
    (root / "Notes.txt").write_bytes(b"notes")
    (root / ".DS_Store").write_bytes(b"hidden")
    monkeypatch.setattr(get_settings(), "sharepoint_mock_dir", root)
    monkeypatch.setattr(get_settings(), "sharepoint_token_file", None)  # no token is needed
    monkeypatch.setattr(get_settings(), "sharepoint_token", "")
    return root


def _browse(client, admin, item_id):
    return client.get("/api/knowledge-bases/browse", headers=admin, params={"drive_id": "mock", "item_id": item_id}).json()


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
    kb = client.post("/api/knowledge-bases", headers=admin, json={"name": "Risk", "library_url": LINK, "scope": scope}).json()
    assert kb["files"] == {"ADDED": 1}
    assert storage.local_path(kb["id"], "/Policies/Credit.pdf").read_bytes() == b"credit"
    assert not storage.local_path(kb["id"], "/Policies/Archive/Old.pdf").exists()

    (mock_dir / "Policies" / "Credit.pdf").write_bytes(b"credit, longer v2")
    (mock_dir / "Policies" / "Market.pdf").write_bytes(b"market")
    client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=admin)
    items = {i["path"]: i["status"] for i in client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=admin).json()}
    assert (items["/Policies/Credit.pdf"], items["/Policies/Market.pdf"]) == ("MODIFIED", "ADDED")

    os.rename(mock_dir / "Policies" / "Market.pdf", mock_dir / "Policies" / "Market 2026.pdf")  # same file, new name
    (mock_dir / "Policies" / "Credit.pdf").unlink()
    run = client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=admin) and \
        client.get(f"/api/knowledge-bases/{kb['id']}/runs", headers=admin).json()[0]
    items = {i["path"]: i["status"] for i in client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=admin).json()}
    assert items["/Policies/Market 2026.pdf"] == "MODIFIED" and "/Policies/Market.pdf" not in items
    assert "/Policies/Credit.pdf" not in items and run["deleted"] == 1  # gone from SharePoint, gone from kb_item
    assert storage.local_path(kb["id"], "/Policies/Market 2026.pdf").read_bytes() == b"market"


def test_a_missing_mock_folder_fails_the_sync_cleanly(client, login, mock_dir):
    admin = login("admin")
    top = _browse(client, admin, "root")
    kb = client.post("/api/knowledge-bases", headers=admin, json={
        "name": "Notes", "library_url": LINK,
        "scope": [{"item_id": top[1]["item_id"], "kind": "FILE", "mode": "INCLUDE", "path": "/Notes.txt"}]}).json()
    shutil.rmtree(mock_dir)
    client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=admin)
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs", headers=admin).json()[0]
    assert run["status"] == "FAILED" and "doesn't exist" in run["error"]


def test_a_placeholder_token_file_counts_as_no_token(client, login, monkeypatch, tmp_path):
    placeholder = tmp_path / "sharepoint-token"
    placeholder.write_text("# Paste the token on the line below.\n\n", encoding="utf-8")
    monkeypatch.setattr(get_settings(), "sharepoint_mock_dir", None)
    monkeypatch.setattr(get_settings(), "sharepoint_token_file", placeholder)
    r = client.post("/api/knowledge-bases/resolve", headers=login("admin"), json={"url": LINK})
    assert r.status_code == 409 and str(placeholder) in r.json()["detail"]
    from app.knowledge_bases.token import SettingsTokenProvider

    placeholder.write_text("# Paste the token on the line below.\neyJ0eXAi.real.token\n", encoding="utf-8")
    assert SettingsTokenProvider().get() == "eyJ0eXAi.real.token"
