"""Document checker endpoints.

    POST /api/doc-checker/checks                     doc_checker.use (root)   upload files to check (multipart "files")
    GET  /api/doc-checker/checks                     doc_checker.use (root)   your checks, newest first
    GET  /api/doc-checker/checks/{id}                doc_checker.use (root)   one of yours, with its report
    GET  /api/doc-checker/checks/{id}/markdown       doc_checker.use (root)   the text an AI tool would read

Knowledge bases' files are checked in the background after each sync (service.queue_kb):

    GET  /api/knowledge-bases/{id}/checks                         knowledge_bases.view   every file's check (no reports)
    GET  /api/knowledge-bases/{id}/items/{item_id}/check          knowledge_bases.view   one file's check, with its report
    GET  /api/knowledge-bases/{id}/items/{item_id}/check/markdown knowledge_bases.view   its extracted text

Everyone who has signed in may use the document checker: the EVERYONE group holds its USER role
(catalog.py, everyone_role). Each person sees only their own uploads.
"""

import json
import urllib.parse
import uuid

from fastapi import APIRouter, File, UploadFile, status
from fastapi.responses import Response

from app.auth.dependencies import CurrentUser
from app.core.errors import NotFound
from app.db.session import Db
from app.doc_checker import service, worker
from app.doc_checker.models import DocCheck
from app.doc_checker.schemas import CheckDetailOut, CheckOut, KbCheckOut
from app.knowledge_bases import service as kb_service
from app.users import service as users
from app.users.authorization import Can, Param, Root
from app.users.catalog import P, SystemCode

router = APIRouter(prefix="/doc-checker", tags=["document checker"])
kb_router = APIRouter(prefix="/knowledge-bases", tags=["document checker"])
ROOT = Root(SystemCode.DOC_CHECKER)
KB = Param("kb_id", to_node=kb_service.node_of)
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


@router.post("/checks", status_code=status.HTTP_201_CREATED, response_model=list[CheckOut], responses=DENIED)
@Can(P.DOC_CHECK_USE, at=ROOT)
def submit(db: Db, p: CurrentUser, files: list[UploadFile] = File(...)) -> list[CheckOut]:
    me = users.actor(db, p.lan_id)
    checks = service.submit_uploads(db, me, [(f.filename or "", f.file) for f in files])
    worker.notify()
    return [CheckOut(**_fields(c)) for c in checks]


@router.get("/checks", response_model=list[CheckOut], responses=DENIED)
@Can(P.DOC_CHECK_USE, at=ROOT)
def list_mine(db: Db, p: CurrentUser) -> list[CheckOut]:
    return [CheckOut(**_fields(c)) for c in service.mine(db, users.actor(db, p.lan_id))]


@router.get("/checks/{check_id}", response_model=CheckDetailOut, responses={**DENIED, **MISSING})
@Can(P.DOC_CHECK_USE, at=ROOT)
def get_mine(check_id: uuid.UUID, db: Db, p: CurrentUser) -> CheckDetailOut:
    return _detail(service.require_mine(db, users.actor(db, p.lan_id), check_id))


@router.get("/checks/{check_id}/markdown", response_class=Response, responses={**DENIED, **MISSING})
@Can(P.DOC_CHECK_USE, at=ROOT)
def markdown_mine(check_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    return _markdown(service.require_mine(db, users.actor(db, p.lan_id), check_id))


# --------------------------------------------------------------------------- knowledge bases


@kb_router.get("/{kb_id}/checks", response_model=list[KbCheckOut], responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def kb_checks(kb_id: uuid.UUID, db: Db) -> list[KbCheckOut]:
    kb_service.require_kb(db, kb_id)
    return [KbCheckOut(**_fields(c), item_id=c.item_id) for c in service.kb_checks(db, kb_id)]


@kb_router.get("/{kb_id}/items/{item_id}/check", response_model=CheckDetailOut, responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def kb_item_check(kb_id: uuid.UUID, item_id: str, db: Db) -> CheckDetailOut:
    kb_service.require_kb(db, kb_id)
    return _detail(service.require_kb_check(db, kb_id, item_id))


@kb_router.get("/{kb_id}/items/{item_id}/check/markdown", response_class=Response, responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def kb_item_markdown(kb_id: uuid.UUID, item_id: str, db: Db) -> Response:
    kb_service.require_kb(db, kb_id)
    return _markdown(service.require_kb_check(db, kb_id, item_id))
