"""Metadata: one model for a space's fields and a document's own fields.

    set_space_metadata      the owner's fields and values (in order); documents not yet approved get
                            the new values at once
    copy_inherited          a new document gets a copy of every space value
    refresh_documents       bring unapproved documents' copies up to date with the space
    set_document_metadata   a maker keeps, overrides or removes each space field, and sets the
                            document's own fields
    freeze                  approval locks the document's values
    entries                 what a document's metadata looks like now, field by field

Callers commit.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.errors import InvalidRequest
from app.db.base import utcnow
from app.spaces.models import (
    DocumentStatus,
    MetadataSource,
    Space,
    SpaceDocument,
    SpaceMetadataField,
    SpaceMetadataValue,
)
from app.users.models import User

MAX_VALUE = 512
OWN_POSITION = 1000  # a former space field kept on a document sorts after the space's fields


def clean_label(label: str) -> str:
    return " ".join((label or "").split())[:64]


def key_of(label: str) -> str:
    return clean_label(label).casefold()


def _clean_value(value: str | None) -> str:
    value = (value or "").strip()
    if len(value) > MAX_VALUE:
        raise InvalidRequest(f"Keep values under {MAX_VALUE} characters.")
    return value


# --------------------------------------------------------------------------- on the space


@dataclass(frozen=True)
class SpaceEntry:
    field: SpaceMetadataField
    value: str


def space_entries(db: Session, space_id: uuid.UUID) -> list[SpaceEntry]:
    fields = db.scalars(select(SpaceMetadataField).where(SpaceMetadataField.space_id == space_id)
                        .order_by(SpaceMetadataField.position)).all()
    values = dict(db.execute(select(SpaceMetadataValue.field_id, SpaceMetadataValue.value).where(
        SpaceMetadataValue.space_id == space_id)).all())
    return [SpaceEntry(f, values.get(f.id) or "") for f in fields]


def set_space_metadata(db: Session, actor: User, space: Space, pairs: list[tuple[str, str]]) -> None:
    """Make the space's fields exactly `pairs` (label, value), in this order. A removed field's values
    stay on documents that changed it or are approved, as their own fields."""
    existing = {f.key: f for f in db.scalars(select(SpaceMetadataField).where(SpaceMetadataField.space_id == space.id))}
    seen: set[str] = set()
    for position, (raw_label, raw_value) in enumerate(pairs):
        label, value = clean_label(raw_label), _clean_value(raw_value)
        if not label:
            raise InvalidRequest("Give every metadata field a name.")
        key = key_of(label)
        if key in seen:
            raise InvalidRequest(f"{label!r} is given twice.")
        seen.add(key)
        field = existing.pop(key, None)
        if field is None:
            field = SpaceMetadataField(space_id=space.id, key=key, label=label, created_by_id=actor.id)
            db.add(field)
            db.flush()
        field.label, field.position = label, position
        row = db.scalar(select(SpaceMetadataValue).where(SpaceMetadataValue.field_id == field.id,
                                                         SpaceMetadataValue.space_id == space.id))
        if row is None:
            db.add(SpaceMetadataValue(field_id=field.id, space_id=space.id, value=value,
                                      source=MetadataSource.OWNER.value, set_by_id=actor.id))
        elif row.value != value:
            row.value, row.set_by_id, row.set_at = value, actor.id, utcnow()
    for field in existing.values():
        _detach_field(db, field)
    db.flush()
    refresh_documents(db, space)


def _detach_field(db: Session, field: SpaceMetadataField) -> None:
    """Remove a space's field. Document values that matter (an override, or a frozen copy on an
    approved document) move to a field of that document; the rest go."""
    for row in db.scalars(select(SpaceMetadataValue).where(SpaceMetadataValue.field_id == field.id,
                                                           SpaceMetadataValue.document_id.is_not(None))).all():
        keep = row.frozen or (row.source == MetadataSource.MAKER.value and row.value is not None)
        if not keep:
            db.delete(row)
            continue
        own = db.scalar(select(SpaceMetadataField).where(SpaceMetadataField.document_id == row.document_id,
                                                         SpaceMetadataField.key == field.key))
        if own is not None:  # the document already has its own field with that name: it wins
            db.delete(row)
            continue
        own = SpaceMetadataField(document_id=row.document_id, key=field.key, label=field.label,
                                 position=OWN_POSITION + field.position)
        db.add(own)
        db.flush()
        row.field_id = own.id
    db.execute(delete(SpaceMetadataValue).where(SpaceMetadataValue.field_id == field.id,
                                                SpaceMetadataValue.space_id.is_not(None)))
    db.flush()
    db.delete(field)


# --------------------------------------------------------------------------- inheritance


def copy_inherited(db: Session, doc: SpaceDocument, space: Space) -> None:
    for e in space_entries(db, space.id):
        db.add(SpaceMetadataValue(field_id=e.field.id, document_id=doc.id, value=e.value,
                                  source=MetadataSource.INHERITED.value))


def refresh_documents(db: Session, space: Space) -> None:
    """Bring the space-value copies of every unapproved document in the space up to date.
    Approved documents (frozen values) and makers' overrides are left alone."""
    current = space_entries(db, space.id)
    docs = db.scalars(select(SpaceDocument.id).where(
        SpaceDocument.space_id == space.id, SpaceDocument.deleted_at.is_(None),
        SpaceDocument.status != DocumentStatus.APPROVED.value)).all()
    if not docs or not current:
        return
    rows = {(r.document_id, r.field_id): r for r in db.scalars(
        select(SpaceMetadataValue).where(SpaceMetadataValue.document_id.in_(docs)))}
    for doc_id in docs:
        for e in current:
            row = rows.get((doc_id, e.field.id))
            if row is None:
                db.add(SpaceMetadataValue(field_id=e.field.id, document_id=doc_id, value=e.value,
                                          source=MetadataSource.INHERITED.value))
            elif row.source == MetadataSource.INHERITED.value and not row.frozen:
                row.value = e.value
    db.flush()


def freeze(db: Session, doc: SpaceDocument) -> None:
    db.execute(update(SpaceMetadataValue).where(SpaceMetadataValue.document_id == doc.id).values(frozen=True))


# --------------------------------------------------------------------------- on a document


@dataclass(frozen=True)
class Entry:
    field_id: uuid.UUID
    label: str
    value: str | None
    state: str  # inherited | overridden | removed | own | suggested
    space_value: str | None  # for overridden / removed: the space's current value
    space_field: bool  # one of the space's fields (else the document's own)
    overridable: bool


def entries(db: Session, docs: Iterable[SpaceDocument], space: Space) -> dict[uuid.UUID, list[Entry]]:
    """Each document's metadata, field by field: the space's fields first (in their order), then the
    document's own."""
    docs = list(docs)
    if not docs:
        return {}
    current = {e.field.id: e for e in space_entries(db, space.id)}
    rows = db.execute(select(SpaceMetadataValue, SpaceMetadataField).join(SpaceMetadataField)
                      .where(SpaceMetadataValue.document_id.in_([d.id for d in docs]))).all()
    out: dict[uuid.UUID, list[tuple[tuple, Entry]]] = {d.id: [] for d in docs}
    for row, field in rows:
        if field.document_id is not None:
            state = "own"
        elif row.source == MetadataSource.INHERITED.value:
            state = "inherited"
        elif row.source == MetadataSource.LLM.value:
            state = "suggested"
        else:
            state = "removed" if row.value is None else "overridden"
        live = current.get(field.id)
        entry = Entry(field_id=field.id, label=field.label, value=row.value, state=state,
                      space_value=live.value if live and state in ("overridden", "removed") else None,
                      space_field=field.space_id is not None, overridable=field.overridable)
        order = (0, field.position) if field.space_id else (1, field.position)
        out[row.document_id].append((order, entry))
    return {doc_id: [e for _, e in sorted(items, key=lambda x: x[0])] for doc_id, items in out.items()}


def set_document_metadata(db: Session, actor: User, doc: SpaceDocument, space: Space,
                          inherited: dict[uuid.UUID, tuple[str, str | None]], own: list[tuple[str, str]]) -> None:
    """`inherited`: space field id -> ("inherit" | "override" | "remove", value). Fields not mentioned
    stay as they are. `own`: the document's own fields, exactly these (label, value), in order."""
    available = {e.field.id: e for e in space_entries(db, space.id)}
    rows = {r.field_id: r for r in db.scalars(select(SpaceMetadataValue).where(SpaceMetadataValue.document_id == doc.id))}
    for field_id, (state, value) in inherited.items():
        e = available.get(field_id)
        if e is None:
            raise InvalidRequest("That field isn't one of this space's.")
        if state != "inherit" and not e.field.overridable:
            raise InvalidRequest(f"{e.field.label} can't be changed on a document.")
        row = rows.get(field_id)
        if row is None:
            row = SpaceMetadataValue(field_id=field_id, document_id=doc.id, source=MetadataSource.INHERITED.value)
            db.add(row)
        if state == "inherit":
            row.source, row.value = MetadataSource.INHERITED.value, e.value
        elif state == "override":
            row.source, row.value = MetadataSource.MAKER.value, _clean_value(value)
        elif state == "remove":
            row.source, row.value = MetadataSource.MAKER.value, None
        else:
            raise InvalidRequest("Each space field is inherit, override or remove.")
        row.set_by_id, row.set_at = actor.id, utcnow()

    taken = {e.field.key for e in available.values()}
    existing = {f.key: f for f in db.scalars(select(SpaceMetadataField).where(SpaceMetadataField.document_id == doc.id))}
    seen: set[str] = set()
    for position, (raw_label, raw_value) in enumerate(own):
        label, value = clean_label(raw_label), _clean_value(raw_value)
        if not label:
            raise InvalidRequest("Give each additional field a name.")
        key = key_of(label)
        if key in taken:
            raise InvalidRequest(f"{label!r} is already one of the space's fields; change it there.")
        if key in seen:
            raise InvalidRequest(f"{label!r} is given twice.")
        seen.add(key)
        field = existing.pop(key, None)
        if field is None:
            field = SpaceMetadataField(document_id=doc.id, key=key, label=label, created_by_id=actor.id)
            db.add(field)
            db.flush()
        field.label, field.position = label, position
        row = db.scalar(select(SpaceMetadataValue).where(SpaceMetadataValue.field_id == field.id,
                                                         SpaceMetadataValue.document_id == doc.id))
        if row is None:
            db.add(SpaceMetadataValue(field_id=field.id, document_id=doc.id, value=value,
                                      source=MetadataSource.MAKER.value, set_by_id=actor.id))
        else:
            row.value, row.set_by_id, row.set_at = value, actor.id, utcnow()
    for field in existing.values():
        db.execute(delete(SpaceMetadataValue).where(SpaceMetadataValue.field_id == field.id))
        db.delete(field)
    db.flush()
