"""Document checker endpoints.

    POST /api/doc-checker/check                      doc_checker.use (root)   check one file now (multipart "file"):
                                                                              its score, report and extracted text;
                                                                              nothing is stored

Knowledge bases' files are checked in the background after each sync (service.queue_kb):

    GET  /api/knowledge-bases/{id}/checks                         knowledge_bases.view   every file's check (no reports)
    GET  /api/knowledge-bases/{id}/items/{item_id}/check          knowledge_bases.view   one file's check, with its report
    GET  /api/knowledge-bases/{id}/items/{item_id}/check/markdown knowledge_bases.view   its extracted text

A space's documents are checked in the background after each upload, restore or discard
(service.queue_space): each version once, and again if a draft's file is replaced. The report is
of the version the person sees, so a checker deciding on a submission sees the submitted file's:

    GET  /api/spaces/{id}/documents/{doc}/check            spaces.view, or admin   its check, with its report (?published)
    GET  /api/spaces/{id}/documents/{doc}/check/markdown   spaces.view, or admin   its extracted text (?published)

Everyone who has signed in may use the document checker: the EVERYONE group holds its USER role
(catalog.py, everyone_role).
"""

import json
import urllib.parse
import uuid

from fastapi import APIRouter, File, UploadFile
from fastapi.responses import Response

from app.auth.dependencies import CurrentUser
from app.core.errors import NotFound
from app.db.session import Db
from app.doc_checker import service
from app.doc_checker.models import DocCheck
from app.doc_checker.schemas import CheckDetailOut, CheckResultOut, KbCheckOut
from app.knowledge_bases import service as kb_service
from app.spaces import documents as space_docs
from app.spaces import versions as space_versions
from app.spaces.router import ROOT as SPACES_ROOT
from app.spaces.router import SPACE
from app.users import service as users
from app.users.authorization import Can, Param, Root
from app.users.catalog import P, SystemCode

router = APIRouter(prefix="/doc-checker", tags=["document checker"])
kb_router = APIRouter(prefix="/knowledge-bases", tags=["document checker"])
space_router = APIRouter(prefix="/spaces", tags=["document checker"])
ROOT = Root(SystemCode.DOC_CHECKER)
KB = Param("kb_id", to_node=kb_service.node_of)
KB_ROOT = Root(SystemCode.KNOWLEDGE_BASES)  # its administrators see every knowledge base
DENIED = {403: {"description": "Caller lacks the permission"}}
MISSING = {404: {"description": "No such check"}}


def _fields(c: DocCheck) -> dict:
    return dict(id=c.id, file_name=c.file_name, file_type=c.file_type, size=c.size, status=c.status, score=c.score,
                grade=c.grade, units=c.units, unit_name=c.unit_name, error=c.error, created_at=c.created_at,
                finished_at=c.finished_at)


def _detail(c: DocCheck) -> CheckDetailOut:
    return CheckDetailOut(**_fields(c), report=json.loads(c.report) if c.report else None, has_markdown=bool(c.markdown))


def _markdown(c: DocCheck) -> Response:
    if not c.markdown:
        raise NotFound("There's no extracted text for this check.")
    name = (c.file_name.rsplit(".", 1)[0] or "document") + ".md"
    return Response(c.markdown, media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename*=utf-8''{urllib.parse.quote(name)}"})


# --------------------------------------------------------------------------- uploads


@router.post("/check", response_model=CheckResultOut, responses=DENIED)
@Can(P.DOC_CHECK_USE, at=ROOT)
def check_file(db: Db, p: CurrentUser, file: UploadFile = File(...)) -> CheckResultOut:
    """Check one PDF or PowerPoint file and return the result. The file is deleted as soon as it's
    checked, and the result isn't kept: check it again to see it again."""
    done = service.check_upload(db, users.actor(db, p.lan_id), file.filename or "", file.file)
    o, report = done.outcome, done.outcome.report or {}
    return CheckResultOut(
        file_name=done.file_name, file_type=done.file_type, size=done.size, status="DONE" if o.ok else "FAILED",
        score=report.get("score") if o.ok else None, grade=report.get("grade") if o.ok else None,
        units=report.get("units") if o.ok else None, unit_name=(report.get("unit_name") or None) if o.ok else None,
        error=o.error if not o.ok else (report.get("error") or None),
        report=report if o.ok else None, markdown=o.markdown if o.ok else None)


# --------------------------------------------------------------------------- knowledge bases


@kb_router.get("/{kb_id}/checks", response_model=list[KbCheckOut], responses={**DENIED, **MISSING})
@Can(P.KB_CREATE, at=KB_ROOT)
@Can(P.KB_VIEW, at=KB)
def kb_checks(kb_id: uuid.UUID, db: Db) -> list[KbCheckOut]:
    kb_service.require_kb(db, kb_id)
    return [KbCheckOut(**_fields(c), item_id=c.item_id) for c in service.kb_checks(db, kb_id)]


@kb_router.get("/{kb_id}/items/{item_id}/check", response_model=CheckDetailOut, responses={**DENIED, **MISSING})
@Can(P.KB_CREATE, at=KB_ROOT)
@Can(P.KB_VIEW, at=KB)
def kb_item_check(kb_id: uuid.UUID, item_id: str, db: Db) -> CheckDetailOut:
    kb_service.require_kb(db, kb_id)
    return _detail(service.require_kb_check(db, kb_id, item_id))


@kb_router.get("/{kb_id}/items/{item_id}/check/markdown", response_class=Response, responses={**DENIED, **MISSING})
@Can(P.KB_CREATE, at=KB_ROOT)
@Can(P.KB_VIEW, at=KB)
def kb_item_markdown(kb_id: uuid.UUID, item_id: str, db: Db) -> Response:
    kb_service.require_kb(db, kb_id)
    return _markdown(service.require_kb_check(db, kb_id, item_id))


# --------------------------------------------------------------------------- spaces


def _space_check(db, lan_id: str, space_id: uuid.UUID, document_id: uuid.UUID, published: bool) -> DocCheck:
    """The check of the version the person sees (as get_document shows it)."""
    _, _, view, _ = space_docs.get_view(db, users.actor(db, lan_id), space_id, document_id, published)
    return service.require_space_check(db, space_versions.get_version(db, view.doc, view.version).id)


@space_router.get("/{space_id}/documents/{document_id}/check", response_model=CheckDetailOut,
                  responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=SPACES_ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def space_document_check(space_id: uuid.UUID, document_id: uuid.UUID, db: Db, p: CurrentUser,
                         published: bool = False) -> CheckDetailOut:
    return _detail(_space_check(db, p.lan_id, space_id, document_id, published))


@space_router.get("/{space_id}/documents/{document_id}/check/markdown", response_class=Response,
                  responses={**DENIED, **MISSING})
@Can(P.SPACE_CREATE, at=SPACES_ROOT)
@Can(P.SPACE_VIEW, at=SPACE)
def space_document_markdown(space_id: uuid.UUID, document_id: uuid.UUID, db: Db, p: CurrentUser,
                            published: bool = False) -> Response:
    return _markdown(_space_check(db, p.lan_id, space_id, document_id, published))
