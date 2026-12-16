"""The document checker (app/doc_checker): an uploaded file is checked there and then by the supplied
checker and the result handed back, with nothing stored; knowledge base files are checked in the
background after each sync, again only when their content changes, and their results kept; so is
each version of a space's documents, and its checkers see the report of what they decide on."""

import io

import pytest
from pptx import Presentation
from pptx.util import Inches

from app.core.config import get_settings
from app.db.session import new_session
from app.doc_checker import service
from app.doc_checker.models import CheckStatus, DocCheck
from app.doc_checker.service import incoming_dir
from tests.knowledge_bases.test_knowledge_bases import _create, _sync, fake  # noqa: F401

WORDS = ("The quarterly review of the credit risk policy covers the limits that apply to each portfolio "
         "and the controls that the risk committee will use to monitor them during the year ahead.")


def make_pdf(lines: list[str]) -> bytes:
    """A small, valid one-page PDF with real text (Helvetica)."""
    text = "BT /F1 12 Tf 14 TL 72 720 Td " + " ".join(f"({ln}) Tj T*" for ln in lines) + " ET"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(text), text.encode()),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


PDF = make_pdf([WORDS[i:i + 80] for i in range(0, len(WORDS), 80)] * 4)


def make_pptx() -> bytes:
    prs = Presentation()
    for n in (1, 2):
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = f"Credit policy, part {n}"
        slide.placeholders[1].text = WORDS
        slide.notes_slide.notes_text_frame.text = "Speaker notes for this slide."
    prs.core_properties.title = "Credit policy"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _check(client, headers, name, content):
    return client.post("/api/doc-checker/check", headers=headers, files={"file": (name, content, "application/octet-stream")})


def _audits(client, login, action):
    rows = client.get("/api/audit?page_size=100", headers=login("admin")).json()["items"]
    return [e for e in rows if e["action"] == action]


# --------------------------------------------------------------------------- uploads


def test_everyone_signed_in_can_use_it(client, login):
    analyst = login("analyst")  # no grants of their own
    modules = [m["code"] for m in client.get("/api/me/access", headers=analyst).json()["modules"]]
    assert "DOC_CHECKER" in modules
    assert _check(client, analyst, "Policy.pdf", PDF).status_code == 200
    assert client.post("/api/doc-checker/check", files={"file": ("Policy.pdf", PDF)}).status_code == 401


def test_a_file_is_checked_now_and_nothing_is_kept(client, login):
    analyst = login("analyst")
    r = _check(client, analyst, "Policy.pdf", PDF)
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["status"], got["file_type"], got["size"]) == ("DONE", "pdf", len(PDF))
    assert isinstance(got["score"], int) and got["grade"] in "ABCDF"
    assert (got["units"], got["unit_name"]) == (1, "pages")
    assert got["report"]["file"] == "Policy.pdf" and str(incoming_dir()) not in str(got["report"])  # no server paths
    assert {c["key"] for c in got["report"]["checks"]} >= {"extractability", "text_quality"}
    assert got["report"]["units_detail"][0]["label"] == "Page 1"
    assert "quarterly review" in got["markdown"]

    deck = _check(client, analyst, "Deck.pptx", make_pptx()).json()
    assert deck["status"] == "DONE" and (deck["units"], deck["unit_name"]) == (2, "slides")

    assert not any(incoming_dir().iterdir()) if incoming_dir().exists() else True  # the uploads are gone
    with new_session() as db:
        assert db.query(DocCheck).count() == 0  # and no result was stored
    assert service.run_pending() == 0
    assert [e["details"]["files"] for e in _audits(client, login, "doc_check.run")] == [["Deck.pptx"], ["Policy.pdf"]]


@pytest.mark.parametrize("name, content, message", [
    ("Notes.docx", b"x", "isn't a PDF or PowerPoint file"),
    ("Old.ppt", b"x", "isn't a PDF or PowerPoint file"),
    ("Empty.pdf", b"", "is empty"),
])
def test_wrong_files_are_refused(client, login, name, content, message):
    r = _check(client, login("analyst"), name, content)
    assert r.status_code == 422 and message in r.json()["detail"], r.text


def test_the_size_limit(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "doc_checker_max_mb", 1)
    r = _check(client, login("analyst"), "Big.pdf", PDF + b"\0" * 1024 * 1024)
    assert r.status_code == 422 and "larger than the 1 MB limit" in r.json()["detail"]
    assert not any(incoming_dir().iterdir())  # its copy was removed


def test_a_file_name_cant_reach_outside_its_folder(client, login):
    got = _check(client, login("analyst"), "../../etc/Policy.pdf", PDF).json()
    assert got["file_name"] == "Policy.pdf"


def test_an_unreadable_file_fails_cleanly(client, login):
    got = _check(client, login("analyst"), "Broken.pdf", b"this is not a pdf at all").json()
    assert got["status"] == "FAILED" and got["error"] and str(incoming_dir()) not in got["error"]
    assert got["score"] is None and got["report"] is None and got["markdown"] is None


def test_a_check_that_takes_too_long_is_stopped(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "doc_checker_timeout_seconds", 0.001)
    got = _check(client, login("analyst"), "Policy.pdf", PDF).json()
    assert got["status"] == "FAILED" and "took longer than" in got["error"]


# --------------------------------------------------------------------------- knowledge bases


def _kb_checks(client, admin, kb_id):
    return {c["file_name"]: c for c in client.get(f"/api/knowledge-bases/{kb_id}/checks", headers=admin).json()}


def test_synced_files_are_checked_once_per_version(client, login, fake):
    admin = login("admin")
    fake.add("/Policies/Real.pdf", PDF)
    fake.add("/Policies/Deck.pptx", make_pptx())
    kb = _create(client, admin, fake, ("+", "/Policies"))
    checks = _kb_checks(client, admin, kb["id"])
    # PDFs and PowerPoint files only (the .docx files under /Committee aren't selected anyway)
    assert set(checks) == {"Real.pdf", "Deck.pptx", "Credit.pdf", "Market.pdf", "Liquidity.pdf", "Old.pdf"}
    assert {c["status"] for c in checks.values()} == {"PENDING"}

    service.run_pending()
    real = _kb_checks(client, admin, kb["id"])["Real.pdf"]
    assert real["status"] == "DONE" and real["grade"]
    item = next(i for i in client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"] if i["name"] == "Real.pdf")
    report = client.get(f"/api/knowledge-bases/{kb['id']}/items/{item['item_id']}/check", headers=admin).json()
    assert report["report"]["file"] == "Real.pdf" and report["has_markdown"]
    md = client.get(f"/api/knowledge-bases/{kb['id']}/items/{item['item_id']}/check/markdown", headers=admin)
    assert "quarterly review" in md.text
    assert _kb_checks(client, admin, kb["id"])["Credit.pdf"]["status"] == "FAILED"  # "credit v1" isn't a real PDF

    _sync(client, admin, kb["id"])  # nothing changed: nothing to check again
    assert service.run_pending() == 0
    assert _kb_checks(client, admin, kb["id"])["Real.pdf"]["finished_at"] == real["finished_at"]

    fake.change("/Policies/Real.pdf", make_pdf(["A new version of the policy with different words."] * 6))
    _sync(client, admin, kb["id"])
    assert _kb_checks(client, admin, kb["id"])["Real.pdf"]["status"] == "PENDING"  # checked again
    assert service.run_pending() == 1

    fake.change("/Policies/Real.pdf", make_pdf(["A third version."] * 6))
    _sync(client, admin, kb["id"])
    assert service.claim() is not None
    service.recover()  # as at start-up after a stop: a check left RUNNING waits again
    assert _kb_checks(client, admin, kb["id"])["Real.pdf"]["status"] == "PENDING"
    service.run_pending()

    fake.remove("/Policies/Deck.pptx")
    _sync(client, admin, kb["id"])
    assert "Deck.pptx" not in _kb_checks(client, admin, kb["id"])  # gone with the file


def test_a_file_that_changes_while_waiting_is_checked_as_it_is_now(client, login, fake):
    admin = login("admin")
    fake.add("/Policies/Real.pdf", PDF)
    kb = _create(client, admin, fake, ("+", "/Policies"))
    with new_session() as db:  # pretend the queued version is stale: the worker finds a newer file
        db.query(DocCheck).filter(DocCheck.file_name == "Real.pdf").update({"version_tag": "old"})
        db.commit()
    service.run_pending()
    assert "Real.pdf" not in _kb_checks(client, admin, kb["id"])  # dropped; the next sync queues the new one
    _sync(client, admin, kb["id"])
    assert _kb_checks(client, admin, kb["id"])["Real.pdf"]["status"] == CheckStatus.PENDING


def test_kb_checks_need_view_access(client, login, fake):
    admin = login("admin")
    kb = _create(client, admin, fake, ("+", "/Policies"))
    analyst = login("analyst")
    assert client.get(f"/api/knowledge-bases/{kb['id']}/checks", headers=analyst).status_code == 403
    item = client.get(f"/api/knowledge-bases/{kb['id']}/items?page_size=100", headers=admin).json()["items"][0]
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items/{item['item_id']}/check", headers=analyst).status_code == 403
    r = client.get(f"/api/knowledge-bases/{kb['id']}/items/{item['item_id']}/check", headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "PENDING" and r.json()["report"] is None


# --------------------------------------------------------------------------- spaces


@pytest.fixture
def space(client, login):
    """admin owns it; analyst is a maker; ben is a checker."""
    for lan in ("analyst", "ben"):
        login(lan)
    admin = login("admin")
    s = client.post("/api/spaces", headers=admin, json={"name": "Credit policies"}).json()
    for lan, role in (("analyst", "MAKER"), ("ben", "CHECKER")):
        r = client.post(f"/api/spaces/{s['id']}/members", headers=admin, json={"people": [{"lan_id": lan}], "roles": [role]})
        assert r.status_code == 201, r.text
    return s


def _space_upload(client, headers, space, name, data):
    r = client.post(f"/api/spaces/{space['id']}/documents", headers=headers, files=[("files", (name, data))])
    assert r.status_code == 201, r.text
    return r.json()[0]


def _space_doc(client, headers, space, doc, published=False):
    r = client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}?published={str(published).lower()}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def _space_report(client, headers, space, doc, published=False):
    return client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/check?published={str(published).lower()}",
                      headers=headers)


def test_space_documents_are_checked_once_per_file(client, login, space):
    analyst = login("analyst")
    doc = _space_upload(client, analyst, space, "Policy.pdf", PDF)
    assert doc["check"]["status"] == "PENDING"
    other = _space_upload(client, analyst, space, "Limits.docx", b"not checked")
    assert other["check"] is None  # only PDF and PowerPoint files are checked
    assert _space_report(client, analyst, space, other).status_code == 404

    assert service.run_pending() == 1
    got = _space_doc(client, analyst, space, doc)["check"]
    assert got["status"] == "DONE" and got["grade"] and got["score"] is not None
    report = _space_report(client, analyst, space, doc).json()
    assert report["report"]["file"] == "Policy.pdf" and report["has_markdown"]
    md = client.get(f"/api/spaces/{space['id']}/documents/{doc['id']}/check/markdown", headers=analyst)
    assert md.status_code == 200 and "credit risk policy" in md.text
    assert service.queue_space() == 0  # nothing new: start-up queues nothing again

    # a draft's file replaced: its version is checked again
    _space_upload(client, analyst, space, "Policy.pdf", make_pdf(["A new draft of the policy."] * 6))
    assert _space_doc(client, analyst, space, doc)["check"]["status"] == "PENDING"
    assert service.run_pending() == 1


def test_checkers_see_the_report_of_the_submitted_version(client, login, space):
    admin, analyst, ben = login("admin"), login("analyst"), login("ben")
    doc = _space_upload(client, analyst, space, "Policy.pdf", PDF)
    service.run_pending()
    r = client.post(f"/api/spaces/{space['id']}/documents/submit", headers=analyst, json={"ids": [doc["id"]], "expected": {}})
    assert r.status_code == 200, r.text
    task = next(t for t in client.get("/api/approvals?page_size=100", headers=ben).json()["items"]
                if t["details"]["document_id"] == doc["id"])
    assert _space_report(client, ben, space, doc).json()["report"]["file"] == "Policy.pdf"
    r = client.post(f"/api/approvals/{task['id']}/decision", headers=ben, json={"decision": "approve", "comment": ""})
    assert r.status_code == 204, r.text

    # a new version in progress: viewers keep the approved version's report, makers see the new one's
    _space_upload(client, analyst, space, "Policy.pdf", b"not a pdf at all")
    service.run_pending()
    r = client.put(f"/api/spaces/{space['id']}/members", headers=admin, json={"lan_id": "ben", "roles": ["VIEWER"]})
    assert r.status_code == 200, r.text
    assert _space_report(client, ben, space, doc).json()["status"] == "DONE"  # the approved version's
    assert _space_report(client, analyst, space, doc).json()["status"] == "FAILED"
    with new_session() as db:  # one check per version
        assert db.query(DocCheck).filter(DocCheck.source == "SPACE").count() == 2


def test_a_missing_space_file_fails_and_is_tried_again_once_back(client, login, space):
    import uuid

    from app.spaces.documents import files_dir
    from app.spaces.models import SpaceDocument

    analyst = login("analyst")
    doc = _space_upload(client, analyst, space, "Policy.pdf", PDF)
    with new_session() as db:
        path = files_dir() / db.get(SpaceDocument, uuid.UUID(doc["id"])).storage_path
    kept = path.read_bytes()
    path.unlink()
    assert service.run_pending() == 1
    got = _space_report(client, analyst, space, doc).json()
    assert (got["status"], got["error"]) == ("FAILED", service.MISSING_FILE)  # kept, with the reason
    assert service.queue_space() == 0  # not queued again and again

    path.write_bytes(kept)
    assert service.queue_space() == 1  # the file is back: checked again
    service.run_pending()
    assert _space_report(client, analyst, space, doc).json()["status"] == "DONE"
