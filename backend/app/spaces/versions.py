"""Document versions: what each version is, what each person sees, and moving between versions.

A document is a place in a space (folder + filename). Its row is the working copy of the latest
version; space_document_version keeps one row per version. Uploading to the same place again:

    latest is a draft or changes requested   the file is replaced in that version
    latest is approved or rejected           a new version, a draft, starting from the latest's
                                              metadata (space values follow the space again)
    latest is pending approval               refused

Who sees which version: the latest, if its status is one the person may see; otherwise the latest
approved version, if they may see approved documents (viewers keep seeing v1 while v2 is a draft).
Makers and checkers see every version.

    discard   the maker throws away the latest unapproved version; the document falls back to the
              version before it (file, status and metadata as they were)
    restore   an earlier version's file and metadata become the latest again: in place over a draft
              or changes-requested version, else as a new version. It needs approval like any other.

Callers commit.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.errors import Conflict, NotFound
from app.db.base import utcnow
from app.spaces import metadata
from app.spaces.models import (
    DocumentStatus,
    MetadataSource,
    Space,
    SpaceDocument,
    SpaceDocumentVersion,
    SpaceMetadataField,
    SpaceMetadataValue,
)
from app.spaces.service import SpaceAccess
from app.users.models import User

S = DocumentStatus
IN_PLACE = {S.DRAFT.value, S.CHANGES_REQUESTED.value}  # a new file replaces the latest version's
NEW_VERSION = {S.APPROVED.value, S.REJECTED.value}  # a new file is a new version
DISCARDABLE = {S.DRAFT.value, S.CHANGES_REQUESTED.value, S.REJECTED.value}


# --------------------------------------------------------------------------- the latest version


def head(db: Session, doc: SpaceDocument) -> SpaceDocumentVersion:
    v = db.scalar(select(SpaceDocumentVersion).where(SpaceDocumentVersion.document_id == doc.id,
                                                     SpaceDocumentVersion.number == doc.version))
    if v is None:  # every document has its versions; this is a safety net
        v = SpaceDocumentVersion(document_id=doc.id, number=doc.version, filename=doc.filename,
                                 uploaded_by_id=doc.maker_id, created_at=doc.created_at)
        db.add(v)
        sync_head(db, doc, v)
    return v


def sync_head(db: Session, doc: SpaceDocument, v: SpaceDocumentVersion | None = None) -> SpaceDocumentVersion:
    """Copy the document's working state onto its latest version's row."""
    v = v or head(db, doc)
    v.filename, v.content_type, v.size_bytes = doc.filename, doc.content_type, doc.size_bytes
    v.storage_path, v.content_hash, v.status = doc.storage_path, doc.content_hash, doc.status
    v.approval_request_id, v.submitted_at = doc.latest_approval_request_id, doc.submitted_at
    v.updated_at = utcnow()
    return v


def next_number(db: Session, doc: SpaceDocument) -> int:
    """After the highest ever used, discarded ones included, so numbers are never reused."""
    return (db.scalar(select(func.max(SpaceDocumentVersion.number))
                      .where(SpaceDocumentVersion.document_id == doc.id)) or 0) + 1


def new_version(db: Session, doc: SpaceDocument, uploader: User, restored_from: int | None = None) -> SpaceDocumentVersion:
    """Start a new latest version (a draft) on top of an approved or rejected one. The caller sets
    the file on `doc` and then calls sync_head. Metadata carries on from the version before: the
    maker's own values stay, the space's values follow the space again."""
    current = head(db, doc)
    current.metadata_snapshot = snapshot(db, doc)
    current.superseded_at = utcnow()
    doc.version = next_number(db, doc)
    doc.status, doc.latest_approval_request_id, doc.submitted_at = S.DRAFT.value, None, None
    doc.maker_id = uploader.id
    db.execute(update(SpaceMetadataValue).where(SpaceMetadataValue.document_id == doc.id).values(frozen=False))
    v = SpaceDocumentVersion(document_id=doc.id, number=doc.version, filename=doc.filename, uploaded_by_id=uploader.id,
                             restored_from=restored_from)
    db.add(v)
    return v


# --------------------------------------------------------------------------- metadata snapshots


def snapshot(db: Session, doc: SpaceDocument) -> list[dict]:
    """The document's metadata now, enough to show it later and to put it back."""
    rows = db.execute(select(SpaceMetadataValue, SpaceMetadataField).join(SpaceMetadataField)
                      .where(SpaceMetadataValue.document_id == doc.id)).all()
    shown = {e.field_id: e for e in metadata.entries(db, [doc], doc.space)[doc.id]}
    out = []
    for row, field in rows:
        e = shown.get(field.id)
        out.append({
            "field_id": str(field.id), "space_field": field.space_id is not None,
            "key": field.key, "label": field.label, "position": field.position,
            "value": row.value, "source": row.source, "state": e.state if e else "own",
            "overridable": field.overridable,
        })
    return sorted(out, key=lambda x: (not x["space_field"], x["position"]))


def entries_from_snapshot(items: list[dict] | None) -> list[metadata.Entry]:
    return [metadata.Entry(field_id=uuid.UUID(i["field_id"]), label=i["label"], value=i["value"], state=i["state"],
                           space_value=None, space_field=i["space_field"], overridable=i["overridable"])
            for i in items or []]


def put_back(db: Session, doc: SpaceDocument, items: list[dict], *, frozen: bool, actor: User | None) -> None:
    """Make the document's metadata what the snapshot says. A space field that's gone since comes
    back as the document's own field."""
    own_fields = db.scalars(select(SpaceMetadataField.id).where(SpaceMetadataField.document_id == doc.id)).all()
    db.execute(delete(SpaceMetadataValue).where(SpaceMetadataValue.document_id == doc.id))
    if own_fields:
        db.execute(delete(SpaceMetadataField).where(SpaceMetadataField.id.in_(own_fields)))
    db.flush()
    live = set(db.scalars(select(SpaceMetadataField.id).where(SpaceMetadataField.space_id == doc.space_id)))
    taken: set[str] = set()
    for i in items:
        field_id = uuid.UUID(i["field_id"])
        source = i["source"]
        if not (i["space_field"] and field_id in live):
            if i["key"] in taken or (i["space_field"] and i["value"] is None):
                continue  # a removed space field that no longer exists: nothing to keep
            field = SpaceMetadataField(document_id=doc.id, key=i["key"], label=i["label"],
                                       position=i["position"] + (metadata.OWN_POSITION if i["space_field"] else 0),
                                       created_by_id=actor.id if actor else None)
            db.add(field)
            db.flush()
            field_id, source = field.id, MetadataSource.MAKER.value
        taken.add(i["key"])
        db.add(SpaceMetadataValue(field_id=field_id, document_id=doc.id, value=i["value"], source=source, frozen=frozen,
                                  set_by_id=actor.id if actor else None))
    db.flush()


# --------------------------------------------------------------------------- what each person sees


@dataclass(frozen=True)
class View:
    """A document as one person sees it: the latest version, or the latest approved one."""

    doc: SpaceDocument
    version: int
    latest: bool  # the latest version (the working copy); else an earlier, approved one
    filename: str
    content_type: str | None
    size_bytes: int
    storage_path: str
    status: str
    maker_id: int | None
    approval_request_id: uuid.UUID | None
    submitted_at: datetime | None
    updated_at: datetime
    snapshot: list[dict] | None  # an earlier version's metadata


def visible_filter(a: SpaceAccess):
    statuses = a.visible_statuses()
    cond = SpaceDocument.status.in_(statuses)
    if S.APPROVED.value in statuses:
        cond = cond | SpaceDocument.approved_version.is_not(None)
    return cond


def _head_view(d: SpaceDocument) -> View:
    return View(d, d.version, True, d.filename, d.content_type, d.size_bytes, d.storage_path, d.status,
                d.maker_id, d.latest_approval_request_id, d.submitted_at, d.updated_at, None)


def _version_view(d: SpaceDocument, v: SpaceDocumentVersion) -> View:
    return View(d, v.number, False, v.filename, v.content_type, v.size_bytes, v.storage_path, v.status,
                v.uploaded_by_id, v.approval_request_id, v.submitted_at, v.updated_at, v.metadata_snapshot or [])


def _approved_rows(db: Session, docs: list[SpaceDocument]) -> dict[tuple[uuid.UUID, int], SpaceDocumentVersion]:
    """The approved version's row of each document whose approved version isn't its latest."""
    older = [d for d in docs if d.approved_version and d.approved_version != d.version]
    if not older:
        return {}
    return {(v.document_id, v.number): v for v in db.scalars(select(SpaceDocumentVersion).where(
        SpaceDocumentVersion.document_id.in_([d.id for d in older])))}


def views(db: Session, docs: list[SpaceDocument], a: SpaceAccess) -> list[View]:
    """What the person sees of each document (documents they can't see are left out)."""
    statuses = a.visible_statuses()
    approved = _approved_rows(db, [d for d in docs if d.status not in statuses]) if S.APPROVED.value in statuses else {}
    out = []
    for d in docs:
        if d.status in statuses:
            out.append(_head_view(d))
        elif (v := approved.get((d.id, d.approved_version))) is not None:
            out.append(_version_view(d, v))
    return out


# The two lists. Published: every document's latest approved version, for anyone who may see
# approved documents. In progress: the latest version of documents that aren't approved (drafts,
# pending, changes requested, rejected), for those who may see them.

def published_filter():
    return SpaceDocument.approved_version.is_not(None)


def published_views(db: Session, docs: list[SpaceDocument], a: SpaceAccess) -> list[View]:
    if S.APPROVED.value not in a.visible_statuses():
        return []
    approved = _approved_rows(db, docs)
    out = []
    for d in docs:
        if not d.approved_version:
            continue
        if d.approved_version == d.version:
            out.append(_head_view(d))
        elif (v := approved.get((d.id, d.approved_version))) is not None:
            out.append(_version_view(d, v))
    return out


def in_progress_filter(a: SpaceAccess):
    return SpaceDocument.status.in_(a.visible_statuses() - {S.APPROVED.value})


def in_progress_views(docs: list[SpaceDocument], a: SpaceAccess) -> list[View]:
    statuses = a.visible_statuses() - {S.APPROVED.value}
    return [_head_view(d) for d in docs if d.status in statuses]


def list_versions(db: Session, doc: SpaceDocument) -> list[SpaceDocumentVersion]:
    return list(db.scalars(select(SpaceDocumentVersion).where(SpaceDocumentVersion.document_id == doc.id)
                           .order_by(SpaceDocumentVersion.number.desc())))


def get_version(db: Session, doc: SpaceDocument, number: int) -> SpaceDocumentVersion:
    v = db.scalar(select(SpaceDocumentVersion).where(SpaceDocumentVersion.document_id == doc.id,
                                                     SpaceDocumentVersion.number == number))
    if v is None:
        raise NotFound(f"{doc.filename} has no version {number}.")
    return v


# --------------------------------------------------------------------------- discard, restore


def can_discard(db: Session, doc: SpaceDocument) -> bool:
    return doc.status in DISCARDABLE and _previous(db, doc) is not None


def _previous(db: Session, doc: SpaceDocument) -> SpaceDocumentVersion | None:
    return db.scalar(select(SpaceDocumentVersion).where(
        SpaceDocumentVersion.document_id == doc.id, SpaceDocumentVersion.number < doc.version,
        SpaceDocumentVersion.discarded_at.is_(None)).order_by(SpaceDocumentVersion.number.desc()).limit(1))


def discard(db: Session, doc: SpaceDocument, actor: User) -> tuple[int, int]:
    """Throw the latest version away and fall back to the one before. Returns (discarded, now latest)."""
    if doc.status not in DISCARDABLE:
        raise Conflict(f"Version {doc.version} of {doc.filename} is {doc.status.replace('_', ' ')}; it can't be discarded.")
    prev = _previous(db, doc)
    if prev is None:
        raise Conflict(f"{doc.filename} has no earlier version to go back to; delete the document instead.")
    gone = sync_head(db, doc)
    gone.discarded_at, gone.discarded_by_id = utcnow(), actor.id
    gone.metadata_snapshot = snapshot(db, doc)
    discarded = doc.version
    doc.version = prev.number
    doc.filename, doc.content_type, doc.size_bytes = prev.filename, prev.content_type, prev.size_bytes
    doc.storage_path, doc.content_hash, doc.status = prev.storage_path, prev.content_hash, prev.status
    doc.latest_approval_request_id, doc.submitted_at = prev.approval_request_id, prev.submitted_at
    doc.maker_id = prev.uploaded_by_id
    put_back(db, doc, prev.metadata_snapshot or [], frozen=prev.status == S.APPROVED.value, actor=actor)
    prev.superseded_at, prev.metadata_snapshot = None, None
    return discarded, prev.number


def restore(db: Session, doc: SpaceDocument, source: SpaceDocumentVersion, actor: User) -> SpaceDocumentVersion:
    """Make an earlier version's file and metadata the latest again, as a draft (or in place over a
    draft or changes-requested version). Returns the latest version."""
    if source.number == doc.version:
        raise Conflict(f"Version {source.number} is already the latest.")
    if source.discarded_at is not None:
        raise Conflict(f"Version {source.number} was discarded.")
    if doc.status == S.PENDING.value:
        raise Conflict(f"{doc.filename} is waiting for approval; restore a version after it's decided.")
    if doc.status in NEW_VERSION:
        v = new_version(db, doc, actor, restored_from=source.number)
    else:
        v = head(db, doc)
        v.restored_from, v.uploaded_by_id, v.created_at = source.number, actor.id, utcnow()
    doc.filename, doc.content_type, doc.size_bytes = source.filename, source.content_type, source.size_bytes
    doc.storage_path, doc.content_hash = source.storage_path, source.content_hash
    put_back(db, doc, source.metadata_snapshot or [], frozen=False, actor=actor)
    doc.updated_at = utcnow()
    return sync_head(db, doc, v)


def space_of(doc: SpaceDocument) -> Space:
    return doc.space
