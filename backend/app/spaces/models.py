"""Spaces and their documents.

    space                    one per SPACE node in app.users (node_id): its name, grants and deletion
                             live on the node; this row holds what only spaces have
    space_document           a file at a place in a space (folder + filename); the row is the working
                             copy of its latest version
    space_document_version   every version of a document: its file, who uploaded it, how far it got
    space_metadata_field     a field defined on the space (applies to its documents) or on one document
    space_metadata_value     a field's value on the space or on a document
    space_knowledge_base     a knowledge base connected to a space (read-only there; opening its files
                             still needs access to the knowledge base itself)

Each document carries its own copy of every space value (source INHERITED), kept up to date while the
document isn't approved and frozen once it is, so a search is one simple query and an approved
document's record matches what was checked.

Document statuses:
    draft ──submit──> pending_approval ──(Approvals page)──> approved          (metadata locked)
      ^                     │                       └──────> rejected          (resubmitting: a new request)
      │                     └──────────────────────────────> changes_requested (resubmitting: next round)
      └── makers edit drafts, rejected and changes-requested documents
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utcnow, uuid7


class DocumentStatus(StrEnum):
    DRAFT = "draft"
    PENDING = "pending_approval"
    CHANGES_REQUESTED = "changes_requested"  # back with the maker; resubmitting continues the request
    APPROVED = "approved"  # metadata locked
    REJECTED = "rejected"  # back with the maker; resubmitting is a new request


STATUS_CHECK = "status IN ('draft', 'pending_approval', 'changes_requested', 'approved', 'rejected')"


class Space(Base):
    __tablename__ = "space"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # When and by whom its details or metadata fields last changed (documents don't count).
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SpaceDocument(Base):
    """A file at a place in a space: `folder` ("Policies/2026") + `filename`. Uploading the same name
    to the same folder again gives it a new version instead of a second document.

    The row is the working copy of the latest version (`version`): its file, status and, through
    space_metadata_value, its metadata. `approved_version` is the latest approved version's number:
    what viewers see."""

    __tablename__ = "space_document"
    __table_args__ = (
        CheckConstraint(STATUS_CHECK, name="ck_space_document_status"),
        Index("ix_space_document_space_status", "space_id", "status"),
        Index("ix_space_document_place", "space_id", "folder", "filename"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("space.id", ondelete="CASCADE"))
    folder: Mapped[str] = mapped_column(String(512), default="")
    filename: Mapped[str] = mapped_column(String(256))
    content_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    storage_path: Mapped[str] = mapped_column(String(512), default="")  # relative to settings.spaces_dir
    content_hash: Mapped[str] = mapped_column(String(64), default="")  # sha256 of the file
    status: Mapped[str] = mapped_column(String(24), default=DocumentStatus.DRAFT.value)
    maker_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    latest_approval_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # logical (approvals, stage 2)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    version: Mapped[int] = mapped_column(Integer, default=1)  # the latest version's number
    approved_version: Mapped[int | None] = mapped_column(Integer)  # the latest approved version's number
    deleted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    deleted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    space: Mapped[Space] = relationship()


class SpaceDocumentVersion(Base):
    """One version of a document. The latest mirrors the document row (kept in step when it
    changes); an earlier one is fixed once a newer version replaces it, with `metadata_snapshot`
    holding its metadata from that moment. Every version's file is kept."""

    __tablename__ = "space_document_version"
    __table_args__ = (
        UniqueConstraint("document_id", "number", name="uq_space_document_version_number"),
        CheckConstraint(STATUS_CHECK, name="ck_space_document_version_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    document_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("space_document.id", ondelete="CASCADE"))
    number: Mapped[int] = mapped_column(Integer)  # 1, 2, 3 ...
    filename: Mapped[str] = mapped_column(String(256))
    content_type: Mapped[str | None] = mapped_column(String(128))
    size_bytes: Mapped[int] = mapped_column(Integer, default=0)
    storage_path: Mapped[str] = mapped_column(String(512), default="")
    content_hash: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(24), default=DocumentStatus.DRAFT.value)
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid)  # logical (approvals, stage 2)
    restored_from: Mapped[int | None] = mapped_column(Integer)  # the version it was copied from, if restored
    metadata_snapshot: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)  # set when it stops being latest
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    superseded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # a newer version replaced it
    discarded_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # the maker threw it away
    discarded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MetadataSource(StrEnum):
    OWNER = "OWNER"  # set on the space by its owner
    MAKER = "MAKER"  # set on a document by a maker (an override, a removal, or their own field)
    LLM = "LLM"  # later: extracted from the file
    INHERITED = "INHERITED"  # a document's copy of the space's value


class SpaceMetadataField(Base):
    """A metadata field, defined on the space (applies to its documents) or on one document."""

    __tablename__ = "space_metadata_field"
    __table_args__ = (
        CheckConstraint("(space_id IS NULL) <> (document_id IS NULL)", name="ck_space_metadata_field_one_target"),
        UniqueConstraint("space_id", "key", name="uq_space_metadata_field_space_key"),
        UniqueConstraint("document_id", "key", name="uq_space_metadata_field_document_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("space.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("space_document.id", ondelete="CASCADE"))
    key: Mapped[str] = mapped_column(String(64))  # the label, case-folded and trimmed
    label: Mapped[str] = mapped_column(String(64))
    overridable: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SpaceMetadataValue(Base):
    """A field's value on the space or on a document. On a document, a null value means the maker
    removed the field there."""

    __tablename__ = "space_metadata_value"
    __table_args__ = (
        CheckConstraint("(space_id IS NULL) <> (document_id IS NULL)", name="ck_space_metadata_value_one_target"),
        CheckConstraint("source IN ('OWNER', 'MAKER', 'LLM', 'INHERITED')", name="ck_space_metadata_value_source"),
        UniqueConstraint("field_id", "space_id", name="uq_space_metadata_value_field_space"),
        UniqueConstraint("field_id", "document_id", name="uq_space_metadata_value_field_document"),
        Index("ix_space_metadata_value_field_value", "field_id", "value"),
        Index("ix_space_metadata_value_document", "document_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    field_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("space_metadata_field.id", ondelete="CASCADE"))
    space_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("space.id", ondelete="CASCADE"))
    document_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("space_document.id", ondelete="CASCADE"))
    value: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String(16))
    frozen: Mapped[bool] = mapped_column(Boolean, default=False)  # the document is approved: locked
    set_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    set_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    field: Mapped[SpaceMetadataField] = relationship()


class SpaceKnowledgeBase(Base):
    """A knowledge base connected to a space by one of its owners. One knowledge base may be
    connected to many spaces. Deleting either hides the connection (both are soft deleted)."""

    __tablename__ = "space_knowledge_base"
    __table_args__ = (UniqueConstraint("space_id", "kb_id", name="uq_space_knowledge_base"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("space.id", ondelete="CASCADE"), index=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("knowledge_base.id", ondelete="CASCADE"), index=True)
    connected_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    connected_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
