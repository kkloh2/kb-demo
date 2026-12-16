"""Documents in a space: upload, the two lists, metadata, (soft) delete, discard and restore versions.

Status flow (see models.py); submitting and deciding come with the Approvals module (stage 2):
makers edit drafts, rejected and changes-requested documents. Hidden documents answer 404.

Files are kept on local disk under settings.spaces_dir:
    <spaces_dir>/<space id>/<document id>/<upload batch>/<filename>
Every upload has its own folder, so earlier versions' files are kept.
"""

import hashlib
import mimetypes
import re
import shutil
import uuid
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.config import BACKEND_DIR, get_settings
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.db.base import utcnow
from app.spaces import hooks, metadata, service, versions
from app.spaces.models import DocumentStatus, Space, SpaceDocument, SpaceDocumentVersion
from app.spaces.service import SpaceAccess
from app.users.catalog import P
from app.users.models import HierarchyNode, User

S = DocumentStatus
EDITABLE = {S.DRAFT.value, S.REJECTED.value, S.CHANGES_REQUESTED.value}
VIEWS = ("all", "published", "in_progress")


def files_dir() -> Path:
    return Path(get_settings().spaces_dir or BACKEND_DIR / "data" / "spaces")


def _audit(db: Session, action: str, by: User, node: HierarchyNode, space: Space, target_type: str, target_id, **details):
    audit.record(db, action, actor_id=by.id, system_code=node.system_code, node_id=node.id, target_type=target_type,
                 target_id=str(target_id), node_name=node.name, space=str(space.id), **details)


# --------------------------------------------------------------------------- reading


@dataclass(frozen=True)
class DocumentActions:
    submit: bool  # send it for approval
    edit: bool  # change its metadata
    delete: bool
    discard: bool  # throw away the latest version, back to the one before
    new_version: bool  # upload a new file to its place
    versions: bool  # may see every version (makers and checkers)


def actions_for(db: Session, view: versions.View, a: SpaceAccess) -> DocumentActions:
    editable = view.latest and a.upload and view.status in EDITABLE
    return DocumentActions(submit=editable, edit=editable, delete=editable,
                           discard=editable and view.doc.version > 1 and versions.can_discard(db, view.doc),
                           new_version=a.upload and view.doc.status != S.PENDING.value,
                           versions=a.sees_versions)


def _query(space_id: uuid.UUID):
    return select(SpaceDocument).where(SpaceDocument.space_id == space_id, SpaceDocument.deleted_at.is_(None))


def list_documents(db: Session, user: User, space_id: uuid.UUID,
                   view: str = "all") -> tuple[Space, HierarchyNode, list[versions.View], SpaceAccess]:
    """The documents the person may see, each as the version they see. `view`: "all", "published"
    (latest approved versions) or "in_progress" (latest versions that aren't approved)."""
    if view not in VIEWS:
        raise InvalidRequest("view is all, published or in_progress.")
    space, node = service.require_space(db, space_id)
    a = service.access_to(db, user, node)
    cond = {"all": versions.visible_filter(a), "published": versions.published_filter(),
            "in_progress": versions.in_progress_filter(a)}[view]
    docs = list(db.scalars(_query(space_id).where(cond).order_by(SpaceDocument.folder, SpaceDocument.filename)))
    seen = (versions.published_views(db, docs, a) if view == "published"
            else versions.in_progress_views(docs, a) if view == "in_progress" else versions.views(db, docs, a))
    return space, node, seen, a


def get_view(db: Session, user: User, space_id: uuid.UUID, document_id: uuid.UUID,
             published: bool = False) -> tuple[Space, HierarchyNode, versions.View, SpaceAccess]:
    """The document as the person sees it; `published`: its latest approved version (404 if none)."""
    space, node = service.require_space(db, space_id)
    a = service.access_to(db, user, node)
    doc = db.scalar(_query(space_id).where(SpaceDocument.id == document_id))
    seen = [] if doc is None else versions.published_views(db, [doc], a) if published else versions.views(db, [doc], a)
    if doc is not None and not published and (not seen or not seen[0].latest) and _reviewing(db, user, doc):
        # A decision on it is waiting for them (e.g. an owner's sign-off step): they see it as a checker would.
        a = replace(a, permissions=a.permissions | {P.DOC_VIEW_SUBMITTED})
        seen = versions.views(db, [doc], a)
    if not seen:
        raise NotFound("No such document in this space." if not published or doc is None
                       else f"{doc.filename} has no approved version yet.")
    return space, node, seen[0], a


def _reviewing(db: Session, user: User, doc: SpaceDocument) -> bool:
    from app.approvals import service as approvals  # approvals runs spaces' step types; keep the import late

    return doc.status == S.PENDING.value and approvals.is_waiting_for(db, user, "SPACE_DOCUMENT", str(doc.id))


def with_versions(db: Session, user: User, space_id: uuid.UUID, document_id: uuid.UUID):
    """The document, for those who may see its versions (makers and checkers; 404 for others)."""
    space, node, view, a = get_view(db, user, space_id, document_id)
    if not a.sees_versions:
        raise NotFound("No such document in this space.")
    return space, node, view.doc, a


def file_path(item: SpaceDocument | versions.View | SpaceDocumentVersion) -> Path:
    path = files_dir() / item.storage_path
    if not item.storage_path or not path.is_file():
        raise NotFound("The file is missing from storage.")
    return path


def downloaded(db: Session, user: User, space_id: uuid.UUID, doc: SpaceDocument, filename: str, number: int) -> None:
    space, node = service.require_space(db, space_id)
    _audit(db, "space.document_downloaded", user, node, space, "space_document", doc.id, filename=filename, version=number)
    db.commit()


# --------------------------------------------------------------------------- upload


@dataclass(frozen=True)
class IncomingFile:
    relative_path: str  # "report.pdf", or "Policies/2026/report.pdf" from a folder upload
    content_type: str | None
    data: bytes


def clean_relative_path(raw: str) -> tuple[str, str]:
    """("Policies/2026", "report.pdf") from a browser-supplied path: no "..", no absolute paths."""
    parts = [p.strip() for p in (raw or "").replace("\\", "/").split("/")]
    parts = [p for p in parts if p and p not in (".", "..")]
    if not parts:
        raise InvalidRequest("A file has no name.")
    name = re.sub(r"[\x00-\x1f\x7f]", "", parts[-1])[:200]
    folder = "/".join(re.sub(r"[\x00-\x1f\x7f]", "", p)[:100] for p in parts[:-1])[:500]
    if not name or name.startswith("."):
        raise InvalidRequest("A file has no name.")
    return folder, name


@dataclass(frozen=True)
class Uploaded:
    doc: SpaceDocument
    outcome: str  # "new" (a new document), "replaced" (the latest draft's file) or "version" (a new version)


def upload(db: Session, user: User, space_id: uuid.UUID, files: list[IncomingFile]) -> list[Uploaded]:
    """Add the files. A new name in a folder is a new document (a draft with the space's metadata);
    a name that's there already gets the file as its latest version (see versions.py). All or
    nothing: refused if any of them is waiting for approval."""
    s = get_settings()
    if not files:
        raise InvalidRequest("Choose at least one file.")
    if len(files) > s.spaces_max_files_per_upload:
        raise InvalidRequest(f"Upload at most {s.spaces_max_files_per_upload} files at a time.")
    allowed = {e.lower() for e in s.spaces_allowed_extensions}
    limit = s.spaces_max_upload_mb * 1024 * 1024
    planned = []
    seen: set[tuple[str, str]] = set()
    for f in files:
        folder, name = clean_relative_path(f.relative_path)
        ext = PurePosixPath(name).suffix.lower()
        if ext not in allowed:
            raise InvalidRequest(f"{name}: {ext or 'files without an extension'} can't be uploaded. "
                                 f"Allowed: {', '.join(sorted(allowed))}.")
        if len(f.data) > limit:
            raise InvalidRequest(f"{name} is larger than {s.spaces_max_upload_mb} MB.")
        if not f.data:
            raise InvalidRequest(f"{name} is empty.")
        if (folder, name) in seen:
            raise InvalidRequest(f"{_path(folder, name)} is given twice.")
        seen.add((folder, name))
        planned.append((folder, name, f))

    space, node = service.require_space(db, space_id)
    existing = {(d.folder, d.filename): d for d in db.scalars(_query(space_id))}
    waiting = [_path(fo, n) for fo, n, _ in planned
               if (d := existing.get((fo, n))) is not None and d.status == S.PENDING.value]
    if waiting:
        raise Conflict(f"Nothing was uploaded: {', '.join(waiting[:10])}{' and more' if len(waiting) > 10 else ''} "
                       f"{'is' if len(waiting) == 1 else 'are'} waiting for approval. Upload a new version after "
                       "the decision.")

    batch = str(uuid.uuid4())
    done: list[tuple[Uploaded, bytes]] = []
    for folder, name, f in planned:
        doc = existing.get((folder, name))
        if doc is None:
            doc = SpaceDocument(space_id=space_id, folder=folder, filename=name, maker_id=user.id)
            db.add(doc)
            db.flush()
            metadata.copy_inherited(db, doc, space)
            db.add(SpaceDocumentVersion(document_id=doc.id, number=1, filename=name, uploaded_by_id=user.id))
            outcome = "new"
        elif doc.status in versions.NEW_VERSION:
            versions.new_version(db, doc, user)
            outcome = "version"
        else:  # a draft, or back for changes: the new file replaces this version's
            v = versions.head(db, doc)
            v.uploaded_by_id, v.restored_from, v.created_at = user.id, None, utcnow()
            doc.maker_id = user.id
            outcome = "replaced"
        doc.size_bytes, doc.content_hash = len(f.data), hashlib.sha256(f.data).hexdigest()
        doc.content_type = mimetypes.guess_type(name)[0] or f.content_type
        doc.updated_at = utcnow()
        done.append((Uploaded(doc, outcome), f.data))
    db.flush()
    if any(u.outcome == "version" for u, _ in done):
        metadata.refresh_documents(db, space)  # new versions' space values follow the space again

    written: list[Path] = []
    try:
        for u, data in done:
            doc = u.doc
            relative = PurePosixPath(str(space_id), str(doc.id), batch, doc.filename)
            target = files_dir() / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            written.append(target)
            doc.storage_path = str(relative)
            versions.sync_head(db, doc)
        _audit(db, "space.documents_uploaded", user, node, space, "space", space.id, batch=batch,
               files=[{"name": _path(u.doc.folder, u.doc.filename), "size": u.doc.size_bytes,
                       "version": u.doc.version, "outcome": u.outcome} for u, _ in done])
        db.commit()
    except Exception:
        db.rollback()
        for path in written:
            shutil.rmtree(path.parent, ignore_errors=True)
        raise
    hooks.run_files_changed([u.doc.id for u, _ in done])
    return [u for u, _ in done]


def _path(folder: str, name: str) -> str:
    return "/".join(x for x in (folder, name) if x)


# --------------------------------------------------------------------------- metadata


def update_metadata(db: Session, user: User, space_id: uuid.UUID, document_id: uuid.UUID,
                    inherited: dict[uuid.UUID, tuple[str, str | None]], own: list[tuple[str, str]]) -> SpaceDocument:
    space, node, view, _ = get_view(db, user, space_id, document_id)
    doc = view.doc
    if doc.status not in EDITABLE:
        raise Conflict(f"{doc.filename} is {label(doc.status)}; its metadata can't be changed.")

    def values() -> dict[str, str | None]:
        return {e.label: e.value for e in metadata.entries(db, [doc], space)[doc.id]}

    before = values()
    metadata.set_document_metadata(db, user, doc, space, inherited, own)
    db.flush()
    after = values()
    doc.updated_at = utcnow()
    versions.sync_head(db, doc)
    if before != after:
        _audit(db, "space.document_metadata_set", user, node, space, "space_document", doc.id,
               filename=doc.filename, before=before, after=after)
    db.commit()
    return doc


# --------------------------------------------------------------------------- delete, discard, restore


def delete_documents(db: Session, user: User, space_id: uuid.UUID, ids: list[uuid.UUID]) -> list[SpaceDocument]:
    """Soft-delete drafts, rejected and changes-requested documents (kept, hidden). All or nothing. Commits."""
    if not ids:
        raise InvalidRequest("Choose at least one document.")
    space, node = service.require_space(db, space_id)
    statuses = service.access_to(db, user, node).visible_statuses()
    found = {d.id: d for d in db.scalars(_query(space_id).where(SpaceDocument.id.in_(set(ids))))}
    missing = [i for i in dict.fromkeys(ids) if i not in found or found[i].status not in statuses]
    if missing:
        raise NotFound(f"No document {', '.join(map(str, missing))} in this space.")
    docs = [found[i] for i in dict.fromkeys(ids)]
    locked = [f"{d.filename} is {label(d.status)}" for d in docs if d.status not in EDITABLE]
    if locked:
        raise Conflict("Nothing was deleted: " + "; ".join(locked[:10]) + ".")
    now = utcnow()
    for doc in docs:
        doc.deleted_at, doc.deleted_by_id = now, user.id
    from app.spaces import approvals  # imports this module

    approvals.cancel(db, docs, user, "The document was deleted.")
    _audit(db, "space.documents_deleted", user, node, space, "space", space.id, files=[d.filename for d in docs])
    db.commit()
    return docs


def discard_version(db: Session, user: User, space_id: uuid.UUID, document_id: uuid.UUID) -> SpaceDocument:
    """Throw away the latest (unapproved) version; the document goes back to the version before it. Commits."""
    space, node, view, a = get_view(db, user, space_id, document_id)
    doc = view.doc
    from app.spaces import approvals  # imports this module

    approvals.cancel(db, [doc], user, f"Version {doc.version} was discarded.")
    gone, now = versions.discard(db, doc, user)
    metadata.refresh_documents(db, space)
    doc.updated_at = utcnow()
    _audit(db, "space.document_version_discarded", user, node, space, "space_document", doc.id,
           filename=doc.filename, discarded=gone, now_latest=now)
    db.commit()
    hooks.run_files_changed([doc.id])
    return doc


def restore_version(db: Session, user: User, space_id: uuid.UUID, document_id: uuid.UUID, number: int) -> SpaceDocument:
    """An earlier version's file and metadata become the latest again, as a draft. Commits."""
    space, node, doc, _ = with_versions(db, user, space_id, document_id)
    source = versions.get_version(db, doc, number)
    v = versions.restore(db, doc, source, user)
    metadata.refresh_documents(db, space)
    _audit(db, "space.document_version_restored", user, node, space, "space_document", doc.id,
           filename=doc.filename, restored=number, as_version=v.number)
    db.commit()
    hooks.run_files_changed([doc.id])
    return doc


def label(status: str) -> str:
    return {"draft": "a draft", "pending_approval": "pending approval", "approved": "approved",
            "rejected": "rejected", "changes_requested": "back for changes"}.get(status, status)


def makers(db: Session, ids: set[int | None]) -> dict[int, User]:
    ids = {i for i in ids if i}
    return {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))} if ids else {}
