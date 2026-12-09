"""A knowledge base's approval evidence: the files that show its creation was approved.

    read_uploads(files)          check and read uploaded files (type, size, count)
    add(db, by, kb_id, files)    store them (also used by service.create, where at least one is required)
    remove(db, by, kb_id, id)    delete one; the last one can't be removed
    listed(db, kb_id) / get()    the files (without their content) / one file with its content

The files are kept in the database (kb_approval_file), never copied to storage. Adding and removing
are written to the audit log. Viewing follows the knowledge base's view permission; adding and
removing need knowledge_bases.manage on it, or knowledge_bases.create at the root (platform admins).
"""

import hashlib
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from app.audit import service as audit
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.knowledge_bases.models import KbApprovalFile
from app.users.models import HierarchyNode, User

MAX_MB = 25  # per file
MAX_FILES = 10  # per upload (the frontend's FileDrop holds the same)
TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".msg": "application/vnd.ms-outlook",
    ".eml": "message/rfc822",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}
ALLOWED = "PDF, PNG, JPG, Outlook email (.msg, .eml), Word or Excel"


@dataclass(frozen=True)
class Upload:
    file_name: str
    content_type: str  # from the extension, not from what the browser said
    content: bytes


def _clean_name(name: str) -> str:
    """No folders, no control characters, not too long."""
    name = re.sub(r"[\x00-\x1f\x7f/\\]", "", Path((name or "").replace("\\", "/")).name).strip().lstrip(".")
    if len(name) > 200:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: 200 - len(ext) - 1] + dot + ext) if dot else name[:200]
    return name


def read_uploads(files: list[tuple[str, BinaryIO]]) -> list[Upload]:
    """Check and read the files. All or nothing: one wrong file refuses the lot."""
    if len(files) > MAX_FILES:
        raise InvalidRequest(f"Upload at most {MAX_FILES} approval files at a time.")
    out: list[Upload] = []
    for raw, stream in files:
        name = _clean_name(raw)
        kind = TYPES.get(Path(name).suffix.lower()) if name else None
        if kind is None:
            raise InvalidRequest(f"{raw or 'That file'} can't be used as approval evidence: use {ALLOWED}.")
        content = stream.read(MAX_MB * 1024 * 1024 + 1)
        if len(content) > MAX_MB * 1024 * 1024:
            raise InvalidRequest(f"{name} is larger than the {MAX_MB} MB limit for approval evidence.")
        if not content:
            raise InvalidRequest(f"{name} is empty.")
        out.append(Upload(name, kind, content))
    return out


def add(db: Session, by: User, kb_id: uuid.UUID, node: HierarchyNode, uploads: list[Upload]) -> list[KbApprovalFile]:
    """Store the files and record it. The caller commits."""
    if not uploads:
        raise InvalidRequest("Upload the approval evidence: at least one file.")
    rows = [KbApprovalFile(kb_id=kb_id, file_name=u.file_name, content_type=u.content_type, size=len(u.content),
                           sha256=hashlib.sha256(u.content).hexdigest(), content=u.content, uploaded_by_id=by.id)
            for u in uploads]
    db.add_all(rows)
    db.flush()
    audit.record(db, "kb.approval_added", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="knowledge_base", target_id=str(kb_id), node_name=node.name,
                 files=[{"id": str(r.id), "name": r.file_name, "size": r.size, "sha256": r.sha256} for r in rows])
    return rows


def remove(db: Session, by: User, kb_id: uuid.UUID, node: HierarchyNode, file_id: uuid.UUID) -> None:
    """Delete one file and record it. The caller commits."""
    row = db.get(KbApprovalFile, file_id)
    if row is None or row.kb_id != kb_id:
        raise NotFound("No such approval file.")
    if count(db, kb_id) <= 1:
        raise Conflict("A knowledge base needs at least one approval evidence file. Add another before removing this one.")
    db.delete(row)
    audit.record(db, "kb.approval_removed", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="knowledge_base", target_id=str(kb_id), node_name=node.name,
                 file={"id": str(row.id), "name": row.file_name, "size": row.size, "sha256": row.sha256})


def count(db: Session, kb_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).select_from(KbApprovalFile).where(KbApprovalFile.kb_id == kb_id)) or 0


def listed(db: Session, kb_id: uuid.UUID) -> list[KbApprovalFile]:
    return list(db.scalars(select(KbApprovalFile).where(KbApprovalFile.kb_id == kb_id)
                           .order_by(KbApprovalFile.uploaded_at.desc())))


def get(db: Session, kb_id: uuid.UUID, file_id: uuid.UUID) -> KbApprovalFile:
    row = db.scalar(select(KbApprovalFile).options(undefer(KbApprovalFile.content))
                    .where(KbApprovalFile.id == file_id, KbApprovalFile.kb_id == kb_id))
    if row is None:
        raise NotFound("No such approval file.")
    return row
