"""Knowledge bases against a fake SharePoint (fake_graph.py): creating one, what each sync does to
each item, the report, the token, the schedule, and who may do what."""

import uuid
import shutil
from datetime import timedelta

import pytest

from app.core.config import get_settings
from app.db.base import utcnow
from app.db.session import new_session
from app.knowledge_bases import scheduler, storage, sync, token
from app.knowledge_bases.models import KnowledgeBase
from tests.knowledge_bases.api import post_kb
from tests.knowledge_bases.fake_graph import LIBRARY_URL, FakeGraph, FakeTokens


@pytest.fixture
def fake(client, monkeypatch):
    shutil.rmtree(storage.staging_roots()[0], ignore_errors=True)  # ids repeat after each reset
    f = FakeGraph().start()
    f.add("/Policies/Credit.pdf", b"credit v1")
    f.add("/Policies/Market.pdf", b"market v1")
    f.add("/Policies/Liquidity.pdf", b"liquidity v1")  # three files in one folder: two pages
    f.add("/Policies/Archive/Old.pdf", b"old")
    f.add("/Committee/Terms.docx", b"terms")
    f.add("/Committee/Minutes.docx", b"minutes")
    f.add("/Drafts/Draft.docx", b"draft")
    tokens = FakeTokens(f)
    monkeypatch.setattr(get_settings(), "graph_base_url", f.base_url)
    monkeypatch.setattr(token, "_provider", tokens)
    f.tokens = tokens
    yield f
    f.stop()


def _scope(fake, *entries):
    """("+", "/Policies") includes, ("-", "/Policies/Archive") excludes; files by their path."""
    out = []
    for sign, path in entries:
        item_id = fake.find(path)
        kind = "FOLDER" if fake.items[item_id]["folder"] else "FILE"
        out.append({"item_id": item_id, "kind": kind, "mode": "INCLUDE" if sign == "+" else "EXCLUDE", "path": path})
    return out


def _create(client, admin, fake, *entries, sync=True, **extra):
    """Create a knowledge base, then (unless sync=False) run its first sync: creating doesn't."""
    body = {"name": "Risk policies", "library_url": LIBRARY_URL, "scope": _scope(fake, *entries), **extra}
    r = post_kb(client, admin, body)
    assert r.status_code == 201, r.text
    if not sync:
        return r.json()
    kb_id = r.json()["id"]
    assert client.post(f"/api/knowledge-bases/{kb_id}/sync", headers=admin).status_code == 202
    return client.get(f"/api/knowledge-bases/{kb_id}", headers=admin).json()


def _report(client, admin, kb_id, run_id):
    """One sync's report as {path: status}."""
    r = client.get(f"/api/knowledge-bases/{kb_id}/runs/{run_id}?page_size=100", headers=admin).json()
    return {i["path"]: i["status"] for i in r["items"]}


def _statuses(client, admin, kb_id):
    return {i["path"]: i["status"] for i in client.get(f"/api/knowledge-bases/{kb_id}/items?page_size=100", headers=admin).json()["items"]}


def _local(kb_id, path):
    """Where the sync put a file: the knowledge base's (default) staging path + its path."""
    return storage.StagingArea(storage.default_paths(kb_id)[0]).path(path)


def _sync(client, admin, kb_id):
    assert client.post(f"/api/knowledge-bases/{kb_id}/sync", headers=admin).status_code == 202
    return client.get(f"/api/knowledge-bases/{kb_id}/runs?page_size=100", headers=admin).json()["items"][0]


# --------------------------------------------------------------------------- creating


def _pages(client, admin, drive_id, item_id):
    """Every page of a folder, as the picker loads them: [[names of page 1], [page 2], …]."""
    pages, cursor = [], None
    while True:
        params = {"drive_id": drive_id, "item_id": item_id, **({"cursor": cursor} if cursor else {})}
        r = client.get("/api/knowledge-bases/browse", headers=admin, params=params)
        assert r.status_code == 200, r.text
        body = r.json()
        pages.append([(e["name"], e["kind"]) for e in body["items"]])
        cursor = body["next"]
        if cursor is None:
            return pages


def test_resolve_and_browse_a_library_one_page_at_a_time(client, login, fake):
    admin = login("admin")
    lib = client.post("/api/knowledge-bases/resolve", headers=admin, json={"url": LIBRARY_URL + "/Forms/AllItems.aspx"}).json()
    assert (lib["library_name"], lib["site_name"], lib["root_item_id"]) == ("Documents", "Group Risk", "root")
    top = _pages(client, admin, lib["drive_id"], "root")  # the fake serves two per page
    assert top == [[("Committee", "FOLDER"), ("Drafts", "FOLDER")], [("Policies", "FOLDER")]]
    policies = _pages(client, admin, lib["drive_id"], fake.find("/Policies"))
    assert [name for page in policies for name, _ in page] == ["Archive", "Credit.pdf", "Liquidity.pdf", "Market.pdf"]
    assert len(policies) == 2  # only that folder, nothing below it


def test_a_cursor_only_ever_leads_to_the_next_page_of_the_same_folder(client, login, fake):
    import base64

    admin = login("admin")
    first = client.get("/api/knowledge-bases/browse", headers=admin, params={"drive_id": "drive-1", "item_id": "root"}).json()
    other = {"drive_id": "drive-1", "item_id": fake.find("/Policies"), "cursor": first["next"]}  # another folder
    evil = base64.urlsafe_b64encode(b"https://evil.example/drives/drive-1/items/root/children?page=2").decode()
    for params in (other, {"drive_id": "drive-1", "item_id": "root", "cursor": evil},
                   {"drive_id": "drive-1", "item_id": "root", "cursor": "%%%not-a-cursor"}):
        r = client.get("/api/knowledge-bases/browse", headers=admin, params=params)
        assert r.status_code == 422 and "next page of this folder" in r.json()["detail"], params


def test_preview_a_library_by_its_drive_id(client, login, fake):
    admin = login("admin")
    lib = client.post("/api/knowledge-bases/resolve", headers=admin, json={"url": LIBRARY_URL}).json()
    p = client.get("/api/knowledge-bases/preview", headers=admin, params={"drive_id": lib["drive_id"]}).json()
    assert (p["library_name"], p["site_name"], p["root_item_id"], p["folders"], p["files"]) == ("Documents", "Group Risk", "root", 3, 0)
    assert client.get("/api/knowledge-bases/preview", headers=admin, params={"drive_id": "nope"}).status_code == 404
    assert client.get("/api/knowledge-bases/preview", headers=login("analyst"), params={"drive_id": "x"}).status_code == 403


def test_a_folder_link_is_not_a_library(client, login, fake):
    r = client.post("/api/knowledge-bases/resolve", headers=login("admin"), json={"url": LIBRARY_URL + "/Policies"})
    assert r.status_code == 422 and "not a document library" in r.json()["detail"]
    r = client.post("/api/knowledge-bases/resolve", headers=login("admin"), json={"url": "https://elsewhere/x"})
    assert r.status_code == 404


def test_creating_syncs_the_selection(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"), ("-", "/Policies/Archive"), ("+", "/Committee/Terms.docx"))
    assert kb["sync_status"] == "READY" and kb["files"] == {"ADDED": 4}
    assert _statuses(client, admin, kb["id"]) == {  # files only
        "/Policies/Credit.pdf": "ADDED", "/Policies/Liquidity.pdf": "ADDED",
        "/Policies/Market.pdf": "ADDED", "/Committee/Terms.docx": "ADDED",
    }
    assert _local(kb["id"], "/Policies/Credit.pdf").read_bytes() == b"credit v1"
    assert _local(kb["id"], "/Committee/Terms.docx").exists()
    assert not _local(kb["id"], "/Policies/Archive").exists() and not _local(kb["id"], "/Committee/Minutes.docx").exists()
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"][0]
    assert (run["trigger"], run["status"], run["added"], run["started_by"]) == ("MANUAL", "SUCCEEDED", 4, "admin")
    report = client.get(f"/api/knowledge-bases/{kb['id']}/runs/{run['id']}?page_size=100", headers=admin).json()
    assert sorted(i["path"] for i in report["items"]) == [  # files only, no folders
        "/Committee/Terms.docx", "/Policies/Credit.pdf", "/Policies/Liquidity.pdf", "/Policies/Market.pdf"]


def test_lists_are_paged_searched_and_sorted(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"), ("-", "/Policies/Archive"), ("+", "/Committee/Terms.docx"))
    url = f"/api/knowledge-bases/{kb['id']}"
    page = client.get(f"{url}/items?page_size=10&sort=name&dir=desc", headers=admin).json()
    assert (page["total"], [i["name"] for i in page["items"]][:2]) == (4, ["Terms.docx", "Market.pdf"])
    assert [i["path"] for i in client.get(f"{url}/items?q=COMMITTEE", headers=admin).json()["items"]] == ["/Committee/Terms.docx"]
    run = client.get(f"{url}/runs?page_size=10", headers=admin).json()["items"][0]
    report = client.get(f"{url}/runs/{run['id']}?page_size=10&q=policies&sort=name", headers=admin).json()
    assert (report["status"], report["total"], [i["path"] for i in report["items"]]) == (
        "SUCCEEDED", 3, ["/Policies/Credit.pdf", "/Policies/Liquidity.pdf", "/Policies/Market.pdf"])
    csv = client.get(f"{url}/runs/{run['id']}/items.csv?q=policies&sort=name&dir=desc", headers=admin)
    assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
    assert [line.split(",")[0] for line in csv.text.strip().splitlines()] == ["Name", "Market.pdf", "Liquidity.pdf", "Credit.pdf"]
    listed = client.get("/api/knowledge-bases?q=nothing", headers=admin).json()
    assert (listed["total"], listed["stats"]["total"]) == (0, 1)


def test_creating_does_not_start_a_sync(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"), sync=False)
    assert (kb["sync_status"], kb["running"], kb["last_sync_at"]) == ("NEW", False, None)
    assert client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"] == []
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"] == []
    assert not any("/content" in u for u in fake.requests)  # nothing downloaded
    assert _sync(client, admin, kb["id"])["status"] == "SUCCEEDED"
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=admin).json()["sync_status"] == "READY"


def test_create_needs_a_name_and_a_selection(client, login, fake):
    admin = login("admin")
    r = post_kb(client, admin, {
        "name": "X", "library_url": LIBRARY_URL, "scope": _scope(fake, ("-", "/Policies"))})
    assert r.status_code == 422


# --------------------------------------------------------------------------- what a sync does


def test_unchanged_changed_new_and_deleted_files(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    fake.change("/Policies/Credit.pdf", b"credit v2")
    fake.remove("/Policies/Market.pdf")
    fake.add("/Policies/Climate.pdf", b"climate")
    run = _sync(client, admin, kb["id"])
    # unmodified: Liquidity.pdf, Archive/Old.pdf (folders aren't counted)
    assert (run["added"], run["modified"], run["deleted"], run["unmodified"]) == (1, 1, 1, 2)
    s = _statuses(client, admin, kb["id"])  # kb_item mirrors SharePoint: the deleted file is gone
    assert s == {"/Policies/Credit.pdf": "MODIFIED", "/Policies/Climate.pdf": "ADDED",
                 "/Policies/Liquidity.pdf": "UNMODIFIED", "/Policies/Archive/Old.pdf": "UNMODIFIED"}
    assert _local(kb["id"], "/Policies/Credit.pdf").read_bytes() == b"credit v2"
    assert not _local(kb["id"], "/Policies/Market.pdf").exists()
    # the latest sync's report: its changes plus the files it found unmodified
    assert _report(client, admin, kb["id"], run["id"]) == {
        "/Policies/Credit.pdf": "MODIFIED", "/Policies/Market.pdf": "DELETED", "/Policies/Climate.pdf": "ADDED",
        "/Policies/Liquidity.pdf": "UNMODIFIED", "/Policies/Archive/Old.pdf": "UNMODIFIED"}
    again = _sync(client, admin, kb["id"])
    assert again["deleted"] == 0 and again["unmodified"] == 4  # reported once
    # an older sync keeps only its changes; nothing Unmodified is stored per sync
    assert _report(client, admin, kb["id"], run["id"]) == {
        "/Policies/Credit.pdf": "MODIFIED", "/Policies/Market.pdf": "DELETED", "/Policies/Climate.pdf": "ADDED"}
    from app.db.session import new_session
    from app.knowledge_bases.models import KbSyncItem
    from sqlalchemy import select
    with new_session() as db:
        assert db.scalars(select(KbSyncItem).where(KbSyncItem.status == "UNMODIFIED")).first() is None
    listed = client.get("/api/knowledge-bases", headers=admin).json()["items"][0]
    assert listed["last_changed_at"] is not None and listed["last_sync_at"] >= listed["last_changed_at"]


def test_new_files_in_a_selected_folder_are_picked_up_but_not_beside_a_selected_file(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"), ("+", "/Committee/Terms.docx"))
    fake.add("/Policies/New/Deep.pdf", b"deep")
    fake.add("/Committee/Agenda.docx", b"agenda")
    _sync(client, admin, kb["id"])
    s = _statuses(client, admin, kb["id"])
    assert s["/Policies/New/Deep.pdf"] == "ADDED" and "/Committee/Agenda.docx" not in s


def test_a_moved_file_is_modified_and_its_old_copy_removed(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    fake.move("/Policies/Credit.pdf", "/Policies/Archive/Credit 2025.pdf")
    _sync(client, admin, kb["id"])
    s = _statuses(client, admin, kb["id"])
    assert s["/Policies/Archive/Credit 2025.pdf"] == "MODIFIED"
    assert not _local(kb["id"], "/Policies/Credit.pdf").exists()
    assert _local(kb["id"], "/Policies/Archive/Credit 2025.pdf").read_bytes() == b"credit v1"


def test_files_over_the_limit_are_skipped(client, login, fake):
    admin = login("admin")
    fake.add("/Policies/Huge.zip", b"0" * (1024 * 1024 + 1))
    kb = _create(client, admin, fake, ("+", "/Policies"), max_file_mb=1)
    items = {i["path"]: i for i in client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"]}
    assert items["/Policies/Huge.zip"]["status"] == "SKIPPED" and "1 MB" in items["/Policies/Huge.zip"]["error"]
    assert not _local(kb["id"], "/Policies/Huge.zip").exists()
    client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"max_file_mb": 2})  # re-syncs
    assert _statuses(client, admin, kb["id"])["/Policies/Huge.zip"] == "ADDED"


def test_refused_files_are_blocked_and_errors_keep_the_previous_copy(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    fake.change("/Policies/Credit.pdf", b"credit v2")
    fake.fail["/Policies/Credit.pdf"] = 500
    fake.fail["/Policies/Market.pdf"] = 403
    fake.change("/Policies/Market.pdf", b"market v2")
    run = _sync(client, admin, kb["id"])
    assert (run["status"], run["failed"], run["blocked"]) == ("PARTIAL", 1, 1)
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=admin).json()["sync_status"] == "PARTIAL"
    assert _local(kb["id"], "/Policies/Credit.pdf").read_bytes() == b"credit v1"  # kept
    del fake.fail["/Policies/Credit.pdf"]
    _sync(client, admin, kb["id"])
    assert _statuses(client, admin, kb["id"])["/Policies/Credit.pdf"] == "MODIFIED"  # retried
    assert _local(kb["id"], "/Policies/Credit.pdf").read_bytes() == b"credit v2"


def test_an_unreadable_folder_is_blocked_and_nothing_below_it_is_deleted(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    fake.fail["/Policies/Archive"] = 403
    run = _sync(client, admin, kb["id"])
    s = _statuses(client, admin, kb["id"])
    assert s["/Policies/Archive/Old.pdf"] == "ADDED" and run["deleted"] == 0  # kept, not deleted
    report = client.get(f"/api/knowledge-bases/{kb['id']}/runs/{run['id']}?page_size=100", headers=admin).json()
    assert "/Policies/Archive" not in {i["path"] for i in report["items"]} and run["blocked"] == 0  # folders aren't sync items
    assert run["status"] == "PARTIAL" and "/Policies/Archive" in run["error"]  # but a blocked one still shows
    assert _local(kb["id"], "/Policies/Archive/Old.pdf").exists()


def test_deselecting_deletes_the_local_copies(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    r = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin,
                     json={"scope": _scope(fake, ("+", "/Policies"), ("-", "/Policies/Archive"))})
    assert r.status_code == 200
    assert "/Policies/Archive/Old.pdf" not in _statuses(client, admin, kb["id"])
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"][0]
    assert _report(client, admin, kb["id"], run["id"])["/Policies/Archive/Old.pdf"] == "DELETED"
    assert not _local(kb["id"], "/Policies/Archive").exists()


def test_the_whole_library_takes_everything_including_new_top_level_items(client, login, fake):
    admin = login("admin")
    whole = {"item_id": "root", "kind": "FOLDER", "mode": "INCLUDE", "path": ""}
    body = {"name": "Everything", "library_url": LIBRARY_URL, "scope": [whole, *_scope(fake, ("-", "/Drafts"))]}
    kb = post_kb(client, admin, body).json()
    _sync(client, admin, kb["id"])
    s = _statuses(client, admin, kb["id"])
    assert "/Policies/Credit.pdf" in s and "/Committee/Terms.docx" in s and "/Policies/Archive/Old.pdf" in s
    assert not any(p.startswith("/Drafts/") for p in s)  # left out under the whole library
    fake.add("/Board/Charter.pdf", b"charter")  # a new top-level folder ...
    fake.add("/Readme.txt", b"readme")  # ... and a new top-level file
    _sync(client, admin, kb["id"])
    s = _statuses(client, admin, kb["id"])
    assert (s["/Board/Charter.pdf"], s["/Readme.txt"]) == ("ADDED", "ADDED")


def test_a_whole_library_entry_must_be_the_root(client, login, fake):
    admin = login("admin")
    wrong = {"item_id": fake.find("/Policies"), "kind": "FOLDER", "mode": "INCLUDE", "path": ""}
    r = post_kb(client, admin, {"name": "X", "library_url": LIBRARY_URL, "scope": [wrong]})
    assert r.status_code == 422 and "whole library" in r.json()["detail"]


def test_a_picked_file_that_disappears_stays_selected_and_comes_back(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Committee/Terms.docx"))
    fake.remove("/Committee/Terms.docx")
    run = _sync(client, admin, kb["id"])
    assert run["deleted"] == 1 and _statuses(client, admin, kb["id"]) == {}
    detail = client.get(f"/api/knowledge-bases/{kb['id']}", headers=admin).json()
    assert [s["path"] for s in detail["scope"]] == ["/Committee/Terms.docx"]  # the selection keeps it
    fake.add("/Committee/Terms.docx", b"terms v2")  # uploaded again: a new SharePoint id
    run = _sync(client, admin, kb["id"])
    assert run["added"] == 1 and _statuses(client, admin, kb["id"]) == {"/Committee/Terms.docx": "ADDED"}
    assert _local(kb["id"], "/Committee/Terms.docx").read_bytes() == b"terms v2"
    fake.add("/Committee/Agenda.docx", b"agenda")  # its neighbours still aren't picked
    _sync(client, admin, kb["id"])
    assert "/Committee/Agenda.docx" not in _statuses(client, admin, kb["id"])


def test_a_synced_file_can_be_viewed(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    credit = next(i for i in client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"]
                  if i["path"] == "/Policies/Credit.pdf")
    assert credit["has_local_copy"] is True
    r = client.get(f"/api/knowledge-bases/{kb['id']}/items/{credit['item_id']}/file", headers=admin)
    assert r.status_code == 200 and r.content == b"credit v1"
    assert r.headers["content-type"] == "application/pdf" and r.headers["content-disposition"].startswith("inline")
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items/nope/file", headers=admin).status_code == 404
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items/{credit['item_id']}/file").status_code == 401


# --------------------------------------------------------------------------- the token and failures


def test_an_expired_token_is_refreshed_once(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    fake.token = "token-2"
    run = _sync(client, admin, kb["id"])
    assert run["status"] == "SUCCEEDED" and fake.tokens.refreshes == 1


def test_an_unreachable_library_fails_the_sync(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    fake.stop()
    run = _sync(client, admin, kb["id"])
    assert run["status"] == "FAILED" and "reach SharePoint" in run["error"]
    detail = client.get(f"/api/knowledge-bases/{kb['id']}", headers=admin).json()
    assert detail["sync_status"] == "FAILED"
    assert _statuses(client, admin, kb["id"])["/Policies/Credit.pdf"] == "ADDED"  # untouched
    fake.start()  # so the fixture can stop it


def test_no_sign_in_configured(client, login, fake, monkeypatch):
    monkeypatch.setattr(token, "_provider", token.CertificateTokenProvider())
    monkeypatch.setattr(get_settings(), "sharepoint_tenant_id", "")
    r = client.post("/api/knowledge-bases/resolve", headers=login("admin"), json={"url": LIBRARY_URL})
    assert r.status_code == 409 and "PORTAL_SHAREPOINT_TENANT_ID" in r.json()["detail"]


# --------------------------------------------------------------------------- schedule


def test_due_syncs_are_started_by_the_scheduler(client, login, fake):
    admin = login("admin")
    daily = _create(client, admin, fake, ("+", "/Policies"), sync_schedule="DAILY")
    manual = _create(client, admin, fake, ("+", "/Drafts"), sync_schedule="MANUAL")
    assert scheduler.tick() == []  # next one is tomorrow
    with new_session() as db:
        db.get(KnowledgeBase, uuid.UUID(daily["id"])).next_sync_at = utcnow() - timedelta(minutes=1)
        db.commit()
    assert scheduler.tick() == [uuid.UUID(daily["id"])]
    runs = client.get(f"/api/knowledge-bases/{daily['id']}/runs?page_size=100", headers=admin).json()["items"]
    assert runs[0]["trigger"] == "SCHEDULE" and runs[0]["started_by"] is None
    assert client.get(f"/api/knowledge-bases/{manual['id']}", headers=admin).json()["next_sync_at"] is None


# --------------------------------------------------------------------------- who may do what


def test_admins_see_the_module_and_create_others_do_not(client, login, fake):
    admin = login("admin")
    analyst = login("analyst")
    modules = [m["code"] for m in client.get("/api/me/access", headers=admin).json()["modules"]]
    assert "KNOWLEDGE_BASES" in modules
    # Everyone sees the module, but only the knowledge bases shared with them.
    assert client.get("/api/knowledge-bases", headers=analyst).json()["can_create"] is False
    assert client.post("/api/knowledge-bases/resolve", headers=analyst, json={"url": LIBRARY_URL}).status_code == 403
    assert client.get("/api/knowledge-bases", headers=admin).json()["can_create"] is True


def test_the_creator_owns_it_and_a_viewer_can_only_look(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    assert "knowledge_bases.manage" in kb["permissions"]
    login("analyst")
    r = client.post(f"/api/nodes/{kb['node_id']}/grants", headers=admin, json={"lan_id": "analyst", "role": "VIEWER"})
    assert r.status_code == 201
    analyst = login("analyst")
    listed = client.get("/api/knowledge-bases", headers=analyst).json()
    assert listed["can_create"] is False and [k["id"] for k in listed["items"]] == [kb["id"]]
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=analyst).status_code == 200
    assert client.post(f"/api/knowledge-bases/{kb['id']}/sync", headers=analyst).status_code == 403
    assert client.patch(f"/api/knowledge-bases/{kb['id']}", headers=analyst, json={"name": "x"}).status_code == 403
    assert client.delete(f"/api/knowledge-bases/{kb['id']}", headers=analyst).status_code == 403


def test_deleting_removes_it_and_its_files(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    assert _local(kb["id"], "").exists()
    assert client.delete(f"/api/knowledge-bases/{kb['id']}", headers=admin).status_code == 204
    assert not _local(kb["id"], "").exists()
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=admin).status_code == 404
    assert client.get("/api/knowledge-bases", headers=admin).json()["items"] == []


def test_changes_are_audited(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"name": "Risk library", "sync_schedule": "DAILY"})
    actions = [e["action"] for e in client.get("/api/audit?page_size=100", headers=admin).json()["items"]]
    assert {"kb.created", "kb.synced", "kb.updated"} <= set(actions)


def test_last_updated_is_a_settings_change_not_a_sync(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    assert (kb["updated_by"], kb["updated_at"]) == ("admin", kb["created_at"])
    _sync(client, admin, kb["id"])
    assert client.get(f"/api/knowledge-bases/{kb['id']}", headers=admin).json()["updated_at"] == kb["updated_at"]
    after = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"description": "New"}).json()
    assert after["updated_at"] > kb["updated_at"] and after["updated_by"] == "admin"
    same = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"description": "New"}).json()
    assert same["updated_at"] == after["updated_at"]  # nothing changed


def test_knowledge_bases_and_syncs_have_uuid7_ids(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    run = client.get(f"/api/knowledge-bases/{kb['id']}/runs?page_size=100", headers=admin).json()["items"][0]
    for value in (kb["id"], run["id"]):
        assert uuid.UUID(value).version == 7
    assert isinstance(kb["node_id"], int)  # its access node keeps a plain id
    assert kb["staging_path"].endswith("/" + kb["id"]) and kb["storage_base"].endswith("/" + kb["id"])  # default paths
    assert _local(kb["id"], "/Policies/Credit.pdf").exists()
    assert client.get(f"/api/knowledge-bases/{kb['id']}/runs/{run['id']}", headers=admin).status_code == 200
    for malformed in ("123", "not-a-uuid"):  # not a UUID at all: a bad request
        assert client.get(f"/api/knowledge-bases/{malformed}", headers=admin).status_code == 422, malformed
    assert client.get(f"/api/knowledge-bases/{uuid.uuid4()}", headers=admin).status_code == 404  # no such one


def test_staged_paths_cannot_escape_the_staging_folder(tmp_path):
    area = storage.StagingArea(str(tmp_path / "kb"))
    assert area.path("/../../etc/passwd") == tmp_path / "kb" / "etc" / "passwd"


# --------------------------------------------------------------------------- daily schedule


def test_manual_is_the_default_and_hourly_does_not_exist(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    assert (kb["sync_schedule"], kb["next_sync_at"]) == ("MANUAL", None)
    r = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"sync_schedule": "HOURLY"})
    assert r.status_code == 422


def test_daily_runs_at_its_time_on_its_days(client, login, fake):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"), sync_schedule="DAILY", sync_time="07:30", sync_days=[0, 2, 4])
    assert (kb["sync_time"], kb["sync_days"], kb["timezone"]) == ("07:30", [0, 2, 4], "Asia/Singapore")
    due = datetime.fromisoformat(kb["next_sync_at"].replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Singapore"))
    assert (due.hour, due.minute, due.weekday() in (0, 2, 4)) == (7, 30, True)

    with new_session() as db:  # from a Tuesday 08:00 in Singapore, the next is Wednesday 07:30
        row = db.get(KnowledgeBase, uuid.UUID(kb["id"]))
        tuesday = datetime(2026, 11, 24, 8, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        nxt = sync.next_sync(row, after=tuesday).astimezone(ZoneInfo("Asia/Singapore"))
        assert (nxt.date().isoformat(), nxt.hour, nxt.minute) == ("2026-11-25", 7, 30)
        monday_early = datetime(2026, 11, 23, 6, 0, tzinfo=ZoneInfo("Asia/Singapore"))
        assert sync.next_sync(row, after=monday_early).astimezone(ZoneInfo("Asia/Singapore")).day == 23  # same day

    r = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"sync_time": "23:00", "sync_days": [6]})
    nxt = datetime.fromisoformat(r.json()["next_sync_at"].replace("Z", "+00:00")).astimezone(ZoneInfo("Asia/Singapore"))
    assert (nxt.weekday(), nxt.hour) == (6, 23)


def test_daily_needs_a_valid_time_and_a_day(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    assert client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"sync_days": []}).status_code == 422
    assert client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"sync_time": "25:00"}).status_code == 422


def test_a_description_has_at_most_500_characters(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"), description="x" * 500)
    assert len(kb["description"]) == 500
    r = client.patch(f"/api/knowledge-bases/{kb['id']}", headers=admin, json={"description": "x" * 501})
    assert r.status_code == 422


def test_creating_with_the_id_shown_while_creating(client, login, fake):
    """GET /new-id gives the id (UUIDv7) and its default paths; creating with it keeps that id. The id
    is required, can be used once, and must be a UUIDv7."""
    import json
    import uuid

    admin = login("admin")
    new = client.get("/api/knowledge-bases/new-id", headers=admin).json()
    assert uuid.UUID(new["id"]).version == 7
    assert (new["staging_path"], new["storage_base"]) == storage.default_paths(uuid.UUID(new["id"]))
    assert client.get("/api/knowledge-bases/new-id", headers=admin).json()["id"] != new["id"]  # a new one each time
    assert client.get("/api/knowledge-bases/new-id", headers=login("analyst")).status_code == 403

    kb = _create(client, admin, fake, ("+", "/Policies"), sync=False, id=new["id"],
                 staging_path=new["staging_path"], storage_base=new["storage_base"])
    assert (kb["id"], kb["staging_path"], kb["storage_base"]) == (new["id"], new["staging_path"], new["storage_base"])

    body = {"name": "Again", "library_url": LIBRARY_URL, "scope": _scope(fake, ("+", "/Policies")), "id": new["id"]}
    r = post_kb(client, admin, body)
    assert r.status_code == 409 and "already exists" in r.json()["detail"]
    r = post_kb(client, admin, {**body, "id": str(uuid.uuid4())})
    assert r.status_code == 422 and "isn't a knowledge base id" in r.json()["detail"]
    del body["id"]
    r = client.post("/api/knowledge-bases", headers=admin, data={"data": json.dumps(body)},
                    files=[("approvals", ("approval.pdf", b"%PDF-1.4", "application/pdf"))])
    assert r.status_code == 422  # the id is required
