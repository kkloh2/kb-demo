"""The document checker: what's checked, in what order, and where results are kept.

    submit_uploads(db, user, files)   save uploaded files and queue a check for each (PENDING)
    queue_kb(kb_id)                   after a knowledge base's sync: queue its new and changed files,
                                      drop the checks of files that are gone (hooks.on_synced)
    claim() / process(check_id)       the worker takes the next PENDING check and runs it
    run_pending()                     run every waiting check now, one after another (tests, tools)
    recover()                         at start-up: checks left RUNNING by a stopped server go back to PENDING

Uploads are checked before knowledge base files, so a person isn't kept waiting behind a large
library. An uploaded file is kept only until its check finishes; the result (score, report,
markdown) stays in doc_check, so a report is never worked out again. A knowledge base file is read
straight from the knowledge base's staging folder, and checked again only when its content (cTag)
changes.
"""

import json
import logging
import re
import shutil
import uuid
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import case, select, update
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import BACKEND_DIR, get_settings
from app.core.errors import InvalidRequest, NotFound
from app.db.base import utcnow, uuid7
from app.db.session import new_session
from app.doc_checker import runner
from app.doc_checker.models import CheckStatus, DocCheck, Source
from app.knowledge_bases.models import KbItem, KnowledgeBase
from app.knowledge_bases.storage import StagingArea
from app.users import access
from app.users.catalog import SystemCode
from app.users.models import HierarchyNode, User

log = logging.getLogger("datahub")
MAX_FILES = 20  # per upload


def incoming_dir() -> Path:
    return Path(get_settings().doc_checker_dir or BACKEND_DIR / "data" / "doc-checker") / "incoming"


def _upload_path(check: DocCheck) -> Path:
    return incoming_dir() / str(check.id) / check.file_name


def clean_name(name: str) -> str:
    """A file name safe to keep and to put on disk: no folders, no control characters, not too long."""
    name = re.sub(r"[\x00-\x1f\x7f/\\]", "", Path((name or "").replace("\\", "/")).name).strip().lstrip(".")
    if len(name) > 200:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 200 - len(ext) - 1] + dot + ext) if dot else name[:200]
    return name


# --------------------------------------------------------------------------- uploads


def submit_uploads(db: Session, user: User, files: list[tuple[str, BinaryIO]]) -> list[DocCheck]:
    """Save the files and queue a check for each. All or nothing: one bad file refuses the lot."""
    if not files:
        raise InvalidRequest("Choose at least one file.")
    if len(files) > MAX_FILES:
        raise InvalidRequest(f"Check at most {MAX_FILES} files at a time.")
    limit = get_settings().doc_checker_max_mb * 1024 * 1024
    names = [clean_name(n) for n, _ in files]
    for raw, name in zip((n for n, _ in files), names):
        if not name or runner.file_type(name) is None:
            raise InvalidRequest(f"{raw or 'That file'} isn't a PDF or PowerPoint file (.pdf, .pptx, .pptm).")

    saved: list[Path] = []
    checks: list[DocCheck] = []
    try:
        for name, (_, stream) in zip(names, files):
            check = DocCheck(id=uuid7(), source=Source.UPLOAD, file_name=name, file_type=runner.file_type(name),
                             status=CheckStatus.PENDING, created_by_id=user.id)
            dest = _upload_path(check)
            dest.parent.mkdir(parents=True, exist_ok=True)
            saved.append(dest.parent)
            size = 0
            with open(dest, "wb") as out:
                while chunk := stream.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise InvalidRequest(f"{name} is larger than the {get_settings().doc_checker_max_mb} MB limit.")
                    out.write(chunk)
            if size == 0:
                raise InvalidRequest(f"{name} is empty.")
            check.size = size
            checks.append(check)
        db.add_all(checks)
        root = access.root_node(db, SystemCode.DOC_CHECKER)
        audit.record(db, "doc_check.requested", actor_id=user.id, system_code=root.system_code, node_id=root.id,
                     target_type="doc_check", target_id=",".join(str(c.id) for c in checks),
                     files=[c.file_name for c in checks])
        db.commit()
    except Exception:
        db.rollback()
        for folder in saved:
            shutil.rmtree(folder, ignore_errors=True)
        raise
    return checks


def mine(db: Session, user: User) -> list[DocCheck]:
    return list(db.scalars(select(DocCheck).where(DocCheck.source == Source.UPLOAD, DocCheck.created_by_id == user.id)
                           .order_by(DocCheck.created_at.desc())))


def require_mine(db: Session, user: User, check_id: uuid.UUID) -> DocCheck:
    check = db.get(DocCheck, check_id)
    if check is None or check.source != Source.UPLOAD or check.created_by_id != user.id:
        raise NotFound("No such check.")  # someone else's check doesn't exist, as far as you're concerned
    return check


# --------------------------------------------------------------------------- knowledge bases


def queue_kb(kb_id: uuid.UUID) -> int:
    """Queue a check for each of the knowledge base's synced PDF and PowerPoint files whose content
    hasn't been checked yet; remove the checks of files no longer in it. Returns how many were queued."""
    queued = 0
    with new_session() as db:
        items = db.scalars(select(KbItem).where(KbItem.kb_id == kb_id, KbItem.kind == "FILE",
                                                KbItem.has_local_copy.is_(True))).all()
        existing = {c.item_id: c for c in db.scalars(select(DocCheck).where(DocCheck.kb_id == kb_id))}
        for item in items:
            kind = runner.file_type(item.name)
            if kind is None:
                continue
            check = existing.pop(item.item_id, None)
            if check is not None:
                check.file_name, check.size = item.name, item.size
                if check.version_tag == item.version_tag:
                    continue  # this content was checked already (or is waiting): keep the result
                _reset(check)
            else:
                check = DocCheck(id=uuid7(), source=Source.KB, kb_id=kb_id, item_id=item.item_id, file_name=item.name,
                                 size=item.size)
                db.add(check)
            check.file_type, check.version_tag, check.status = kind, item.version_tag, CheckStatus.PENDING
            check.created_at = utcnow()
            queued += 1
        for gone in existing.values():  # deleted, no longer selected, or no longer a PDF/PowerPoint
            db.delete(gone)
        db.commit()
    if queued:
        from app.doc_checker import worker

        worker.notify()
    return queued


def _reset(check: DocCheck) -> None:
    check.score = check.grade = check.units = check.unit_name = None
    check.report = check.markdown = check.error = None
    check.started_at = check.finished_at = None


def kb_checks(db: Session, kb_id: uuid.UUID) -> list[DocCheck]:
    return list(db.scalars(select(DocCheck).where(DocCheck.kb_id == kb_id)))


def require_kb_check(db: Session, kb_id: uuid.UUID, item_id: str) -> DocCheck:
    check = db.scalar(select(DocCheck).where(DocCheck.kb_id == kb_id, DocCheck.item_id == item_id))
    if check is None:
        raise NotFound("This file hasn't been checked.")
    return check


# --------------------------------------------------------------------------- running checks


def recover() -> None:
    with new_session() as db:
        db.execute(update(DocCheck).where(DocCheck.status == CheckStatus.RUNNING)
                   .values(status=CheckStatus.PENDING, started_at=None))
        db.commit()


def claim() -> uuid.UUID | None:
    """Take the next waiting check (uploads first, then oldest first) and mark it RUNNING."""
    with new_session() as db:
        for _ in range(5):  # another worker may take it first
            check_id = db.scalar(select(DocCheck.id).where(DocCheck.status == CheckStatus.PENDING)
                                 .order_by(case((DocCheck.source == Source.UPLOAD, 0), else_=1), DocCheck.created_at)
                                 .limit(1))
            if check_id is None:
                return None
            taken = db.execute(update(DocCheck).where(DocCheck.id == check_id, DocCheck.status == CheckStatus.PENDING)
                               .values(status=CheckStatus.RUNNING, started_at=utcnow())).rowcount
            db.commit()
            if taken:
                return check_id
    return None


def process(check_id: uuid.UUID) -> None:
    """Run one RUNNING check and save its result. A check that was re-queued meanwhile (its file
    changed again) is left to its next run."""
    with new_session() as db:
        check = db.get(DocCheck, check_id)
        if check is None or check.status != CheckStatus.RUNNING:
            return
        token, upload = check.started_at, check.source == Source.UPLOAD
        if upload:
            path, name = _upload_path(check), check.file_name
            if not path.is_file():
                _finish(db, check, runner.Outcome(False, error="The uploaded file is no longer there. Check it again."))
                return
        else:
            found = _kb_file(db, check)
            if found is None:  # the file or the knowledge base is gone, or it changed again: nothing to check
                db.delete(check)
                db.commit()
                return
            path, name = found

    try:
        outcome = runner.run(path, name)
    except Exception:
        log.exception("Document check %s failed", check_id)
        outcome = runner.Outcome(False, error="Something went wrong while checking this file.")

    with new_session() as db:
        check = db.get(DocCheck, check_id)
        if check is not None and check.status == CheckStatus.RUNNING and check.started_at == token:
            _finish(db, check, outcome)
    if upload:
        shutil.rmtree(path.parent, ignore_errors=True)  # only the result is kept


def _kb_file(db: Session, check: DocCheck) -> tuple[Path, str] | None:
    kb = db.get(KnowledgeBase, check.kb_id)
    node = db.get(HierarchyNode, kb.node_id) if kb is not None else None
    if kb is None or node is None or node.deleted_at is not None:
        return None
    item = db.scalar(select(KbItem).where(KbItem.kb_id == kb.id, KbItem.item_id == check.item_id, KbItem.kind == "FILE"))
    if item is None or not item.has_local_copy or item.version_tag != check.version_tag:
        return None
    path = StagingArea(kb.staging_path).path(item.path)
    return (path, item.name) if path.is_file() else None


def _finish(db: Session, check: DocCheck, outcome: runner.Outcome) -> None:
    report = outcome.report or {}
    check.status = CheckStatus.DONE if outcome.ok else CheckStatus.FAILED
    check.error = outcome.error if not outcome.ok else (report.get("error") or None)
    if outcome.ok:
        check.score, check.grade = report.get("score"), report.get("grade")
        check.units, check.unit_name = report.get("units"), report.get("unit_name") or None
        check.report = json.dumps(report, default=str)
        check.markdown = outcome.markdown
    check.finished_at = utcnow()
    db.commit()


def run_pending() -> int:
    """Run every waiting check now, one after another. Returns how many ran."""
    ran = 0
    while (check_id := claim()) is not None:
        process(check_id)
        ran += 1
    return ran
