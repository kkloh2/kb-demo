"""The document checker: what's checked, in what order, and where results are kept.

    check_upload(db, user, name, stream)   check one uploaded file now and hand back the result: the
                                           file is kept in a temporary folder only while it's checked,
                                           and neither it nor the result is stored
    queue_kb(kb_id)                   after a knowledge base's sync: queue its new and changed files,
                                      drop the checks of files that are gone (hooks.on_synced)
    queue_space(document_ids)         after an upload or restore in a space: queue each version whose
                                      file hasn't been checked (None: every space document, at start-up)
    claim() / process(check_id)       the worker takes the next PENDING check and runs it
    run_pending()                     run every waiting check now, one after another (tests, tools)
    recover()                         at start-up: checks left RUNNING by a stopped server go back to PENDING

A knowledge base file is read straight from the knowledge base's staging folder, and checked again
only when its content (cTag) changes; its result stays in doc_check. A space document's version is
read from the space's file store and checked again only when its file (sha256) changes, which only
happens to a draft or changes-requested version: approvers see the check of the file they decide on.
A version whose file is missing from the store gets a FAILED check (MISSING_FILE), tried again by
queue_space once the file is back.
"""

import json
import logging
import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import select, update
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
from app.spaces.models import SpaceDocument, SpaceDocumentVersion
from app.users import access
from app.users.catalog import SystemCode
from app.users.models import HierarchyNode, User

log = logging.getLogger("datahub")
MISSING_FILE = "The file is missing from storage."


def incoming_dir() -> Path:
    """Where an uploaded file sits while it's being checked (a temporary folder per file)."""
    return Path(get_settings().doc_checker_dir or BACKEND_DIR / "data" / "doc-checker") / "incoming"


def clean_name(name: str) -> str:
    """A file name safe to keep and to put on disk: no folders, no control characters, not too long."""
    name = re.sub(r"[\x00-\x1f\x7f/\\]", "", Path((name or "").replace("\\", "/")).name).strip().lstrip(".")
    if len(name) > 200:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 200 - len(ext) - 1] + dot + ext) if dot else name[:200]
    return name


# --------------------------------------------------------------------------- uploads


@dataclass(frozen=True)
class Checked:
    file_name: str
    file_type: str
    size: int
    outcome: runner.Outcome


def check_upload(db: Session, user: User, raw_name: str, stream: BinaryIO) -> Checked:
    """Check one uploaded file now. It's written to a temporary folder for the checker and deleted
    straight after; nothing about the result is stored (the audit says who checked which file)."""
    name = clean_name(raw_name)
    file_type = runner.file_type(name) if name else None
    if file_type is None:
        raise InvalidRequest(f"{raw_name or 'That file'} isn't a PDF or PowerPoint file (.pdf, .pptx, .pptm).")
    limit = get_settings().doc_checker_max_mb * 1024 * 1024
    incoming_dir().mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="check-", dir=incoming_dir()) as tmp:
        path = Path(tmp) / name
        size = 0
        with open(path, "wb") as out:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > limit:
                    raise InvalidRequest(f"{name} is larger than the {get_settings().doc_checker_max_mb} MB limit.")
                out.write(chunk)
        if size == 0:
            raise InvalidRequest(f"{name} is empty.")
        root = access.root_node(db, SystemCode.DOC_CHECKER)
        audit.record(db, "doc_check.run", actor_id=user.id, system_code=root.system_code, node_id=root.id,
                     target_type="file", target_id=name, files=[name])
        db.commit()
        try:
            outcome = runner.run(path, name)
        except Exception:
            log.exception("Checking %s failed", name)
            outcome = runner.Outcome(False, error="Something went wrong while checking this file.")
    return Checked(name, file_type, size, outcome)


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


# --------------------------------------------------------------------------- spaces


def queue_space(document_ids: list[uuid.UUID] | None = None) -> int:
    """Queue a check for each version of these documents (None: every document in every space)
    whose PDF or PowerPoint file hasn't been checked yet, or has changed since. Discarded versions
    are left alone. Returns how many were queued."""
    queued = 0
    with new_session() as db:
        q = (select(SpaceDocumentVersion).join(SpaceDocument, SpaceDocument.id == SpaceDocumentVersion.document_id)
             .where(SpaceDocument.deleted_at.is_(None), SpaceDocumentVersion.discarded_at.is_(None),
                    SpaceDocumentVersion.storage_path != ""))
        if document_ids is not None:
            if not document_ids:
                return 0
            q = q.where(SpaceDocumentVersion.document_id.in_(set(document_ids)))
        found = list(db.scalars(q))
        existing = {c.space_version_id: c for c in db.scalars(
            select(DocCheck).where(DocCheck.space_version_id.in_([v.id for v in found])))} if found else {}
        for v in found:
            kind = runner.file_type(v.filename)
            check = existing.get(v.id)
            if kind is None:
                if check is not None:  # restored over by a file the checker doesn't read
                    db.delete(check)
                continue
            if check is not None:
                check.file_name, check.size = v.filename, v.size_bytes
                if check.version_tag == v.content_hash and not (check.error == MISSING_FILE and _space_path(v)):
                    continue  # checked already (or waiting); a missing file is tried again once it's in place
                _reset(check)
            else:
                check = DocCheck(id=uuid7(), source=Source.SPACE, space_version_id=v.id, file_name=v.filename,
                                 size=v.size_bytes)
                db.add(check)
            check.file_type, check.version_tag, check.status = kind, v.content_hash, CheckStatus.PENDING
            check.created_at = utcnow()
            queued += 1
        db.commit()
    if queued:
        from app.doc_checker import worker

        worker.notify()
    return queued


def space_checks(db: Session, version_ids: list[uuid.UUID]) -> dict[uuid.UUID, DocCheck]:
    """The checks of these space document versions, by version id."""
    if not version_ids:
        return {}
    return {c.space_version_id: c for c in db.scalars(select(DocCheck).where(DocCheck.space_version_id.in_(version_ids)))}


def require_space_check(db: Session, version_id: uuid.UUID) -> DocCheck:
    check = db.scalar(select(DocCheck).where(DocCheck.space_version_id == version_id))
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
    """Take the next waiting check (oldest first) and mark it RUNNING."""
    with new_session() as db:
        for _ in range(5):  # another worker may take it first
            check_id = db.scalar(select(DocCheck.id).where(DocCheck.status == CheckStatus.PENDING)
                                 .order_by(DocCheck.created_at)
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
        token = check.started_at
        found = _space_file(db, check) if check.source == Source.SPACE else _kb_file(db, check)
        if found == MISSING_FILE:  # the version is there but its file isn't: say so, don't drop the check
            _finish(db, check, runner.Outcome(False, error=MISSING_FILE))
            return
        if found is None:  # the file or where it lives is gone, or it changed again: nothing to check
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


def _space_path(v: SpaceDocumentVersion) -> Path | None:
    """The version's file on disk, if it's there."""
    from app.spaces.documents import files_dir  # spaces' storage; kept late like the other spaces lookups

    path = files_dir() / v.storage_path if v.storage_path else None
    return path if path is not None and path.is_file() else None


def _space_file(db: Session, check: DocCheck) -> tuple[Path, str] | str | None:
    """The file to check; MISSING_FILE if the version is there but its file isn't (it's recorded as
    a failed check, so it isn't queued again and again); None if the version is gone or its file
    was replaced meanwhile (that newer file has its own check queued)."""
    v = db.get(SpaceDocumentVersion, check.space_version_id)
    if v is None or v.content_hash != check.version_tag:
        return None
    path = _space_path(v)
    return (path, v.filename) if path is not None else MISSING_FILE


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
