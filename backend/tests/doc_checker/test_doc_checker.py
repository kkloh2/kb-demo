"""The document checker (app/doc_checker): uploads checked in the background by the supplied
checker, results kept, each person sees only their own; knowledge base files checked after each
sync, again only when their content changes."""

import io
import uuid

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


def _upload(client, headers, *files):
    return client.post("/api/doc-checker/checks", headers=headers,
                       files=[("files", (name, content, "application/octet-stream")) for name, content in files])


# --------------------------------------------------------------------------- uploads


def test_everyone_signed_in_can_use_it(client, login):
    analyst = login("analyst")  # no grants of their own
    modules = [m["code"] for m in client.get("/api/me/access", headers=analyst).json()["modules"]]
    assert "DOC_CHECKER" in modules
    assert client.get("/api/doc-checker/checks", headers=analyst).json() == []
    assert client.get("/api/doc-checker/checks").status_code == 401


def test_uploads_are_checked_and_the_result_is_kept(client, login):
    analyst = login("analyst")
    r = _upload(client, analyst, ("Policy.pdf", PDF), ("Deck.pptx", make_pptx()))
    assert r.status_code == 201, r.text
    pdf, deck = r.json()
    assert (pdf["status"], pdf["file_type"], pdf["size"]) == ("PENDING", "pdf", len(PDF))
    assert (incoming_dir() / pdf["id"] / "Policy.pdf").read_bytes() == PDF  # kept only until checked

    assert service.run_pending() == 2
    got = client.get(f"/api/doc-checker/checks/{pdf['id']}", headers=analyst).json()
    assert got["status"] == "DONE" and isinstance(got["score"], int) and got["grade"] in "ABCDF"
    assert (got["units"], got["unit_name"]) == (1, "pages")
    assert got["report"]["file"] == "Policy.pdf" and str(incoming_dir()) not in str(got["report"])  # no server paths
    assert {c["key"] for c in got["report"]["checks"]} >= {"extractability", "text_quality"}
    assert got["report"]["units_detail"][0]["label"] == "Page 1"
    assert not (incoming_dir() / pdf["id"]).exists()  # the upload is gone; the result stays

    md = client.get(f"/api/doc-checker/checks/{pdf['id']}/markdown", headers=analyst)
    assert md.status_code == 200 and "quarterly review" in md.text
    assert "Policy.md" in md.headers["content-disposition"]

    slides = client.get(f"/api/doc-checker/checks/{deck['id']}", headers=analyst).json()
    assert slides["status"] == "DONE" and (slides["units"], slides["unit_name"]) == (2, "slides")
    assert [c["file_name"] for c in client.get("/api/doc-checker/checks", headers=analyst).json()] == ["Deck.pptx", "Policy.pdf"]
    assert service.run_pending() == 0  # nothing is worked out again


def test_each_person_sees_only_their_own(client, login):
    analyst, ben = login("analyst"), login("ben")
    [mine] = _upload(client, analyst, ("Policy.pdf", PDF)).json()
    assert client.get("/api/doc-checker/checks", headers=ben).json() == []
    assert client.get(f"/api/doc-checker/checks/{mine['id']}", headers=ben).status_code == 404
    assert client.get(f"/api/doc-checker/checks/{mine['id']}/markdown", headers=ben).status_code == 404


@pytest.mark.parametrize("files, message", [
    ([("Notes.docx", b"x")], "isn't a PDF or PowerPoint file"),
    ([("Policy.pdf", PDF), ("Old.ppt", b"x")], "isn't a PDF or PowerPoint file"),
    ([("Empty.pdf", b"")], "is empty"),
])
def test_wrong_files_are_refused_all_or_nothing(client, login, files, message):
    analyst = login("analyst")
    r = _upload(client, analyst, *files)
    assert r.status_code == 422 and message in r.json()["detail"], r.text
    assert client.get("/api/doc-checker/checks", headers=analyst).json() == []


def test_the_size_limit(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "doc_checker_max_mb", 1)
    analyst = login("analyst")
    before = set(incoming_dir().glob("*/*"))
    r = _upload(client, analyst, ("Small.pdf", PDF), ("Big.pdf", PDF + b"\0" * 1024 * 1024))
    assert r.status_code == 422 and "larger than the 1 MB limit" in r.json()["detail"]
    assert client.get("/api/doc-checker/checks", headers=analyst).json() == []
    assert set(incoming_dir().glob("*/*")) == before  # the first file's copy was removed too


def test_a_file_name_cant_reach_outside_its_folder(client, login):
    analyst = login("analyst")
    [check] = _upload(client, analyst, ("../../etc/Policy.pdf", PDF)).json()
    assert check["file_name"] == "Policy.pdf"


def test_an_unreadable_file_fails_cleanly(client, login):
    analyst = login("analyst")
    [check] = _upload(client, analyst, ("Broken.pdf", b"this is not a pdf at all")).json()
    service.run_pending()
    got = client.get(f"/api/doc-checker/checks/{check['id']}", headers=analyst).json()
    assert got["status"] == "FAILED" and got["error"] and str(incoming_dir()) not in got["error"]
    assert got["score"] is None and got["report"] is None


def test_a_check_that_takes_too_long_is_stopped(client, login, monkeypatch):
    monkeypatch.setattr(get_settings(), "doc_checker_timeout_seconds", 0.001)
    analyst = login("analyst")
    [check] = _upload(client, analyst, ("Policy.pdf", PDF)).json()
    service.run_pending()
    got = client.get(f"/api/doc-checker/checks/{check['id']}", headers=analyst).json()
    assert got["status"] == "FAILED" and "took longer than" in got["error"]


def test_checks_left_running_go_back_to_waiting(client, login):
    analyst = login("analyst")
    [check] = _upload(client, analyst, ("Policy.pdf", PDF)).json()
    assert service.claim() == uuid.UUID(check["id"])
    service.recover()  # as at start-up after a stop
    assert client.get(f"/api/doc-checker/checks/{check['id']}", headers=analyst).json()["status"] == "PENDING"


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
    item = next(i for i in client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=admin).json() if i["name"] == "Real.pdf")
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
    item = client.get(f"/api/knowledge-bases/{kb['id']}/items", headers=admin).json()[0]
    assert client.get(f"/api/knowledge-bases/{kb['id']}/items/{item['item_id']}/check", headers=analyst).status_code == 403
    r = client.get(f"/api/knowledge-bases/{kb['id']}/items/{item['item_id']}/check", headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "PENDING" and r.json()["report"] is None
