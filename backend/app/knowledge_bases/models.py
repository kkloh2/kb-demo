"""Knowledge bases: SharePoint document libraries whose selected folders and files are synced into
its staging_path (local; the sync writes only there) and copied downstream to its storage_base
(a folder, s3:// or hdfs://), each at <path> / <path in the library>; see storage.py.

Knowledge bases and their syncs have UUIDv7 ids (what the API and links use). Each knowledge base
also has its own KNOWLEDGE_BASE node in app.users (node_id), which holds its name and its grants.

    knowledge_base     one per KNOWLEDGE_BASE node: the library, the schedule, the latest state
    kb_scope           what was selected: folders (with everything below, now and later) or single
                       files, INCLUDE or EXCLUDE. The closest entry above an item decides.
    kb_item            every folder and file seen in the selection, with its current status
    kb_sync_run        one row per sync, with counts per status
    kb_sync_item       what happened to each item in a run (the sync report)
    kb_approval_file   the approval evidence for the knowledge base (at least one; the files
                       themselves, kept here in the database, never copied to storage)

Item statuses:
    available     ADDED (new, downloaded), MODIFIED (changed, downloaded again), UNMODIFIED
    unavailable   DELETED (gone or deselected; the local copy is removed), FAILED (an error; the
                  previous copy is kept and it's retried next sync), SKIPPED (over the size limit),
                  BLOCKED (SharePoint refused access)

Access comes from the node's grants (app.users): OWNER changes and syncs, VIEWER looks.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, LargeBinary, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.db.base import Base, UTCDateTime, utcnow, uuid7

AVAILABLE = ("ADDED", "MODIFIED", "UNMODIFIED")
UNAVAILABLE = ("DELETED", "FAILED", "SKIPPED", "BLOCKED")
ITEM_STATUSES = AVAILABLE + UNAVAILABLE


class Schedule:
    MANUAL = "MANUAL"
    DAILY = "DAILY"  # at sync_time on sync_days, in settings.knowledge_base_timezone


class KbStatus:
    NEW = "NEW"  # created, never synced yet (creating one doesn't start a sync)
    SYNCING = "SYNCING"
    READY = "READY"  # last sync finished with nothing failed or blocked
    PARTIAL = "PARTIAL"  # last sync finished, but some items failed or were blocked
    FAILED = "FAILED"  # last sync couldn't run (e.g. the library was unreachable)


class KnowledgeBase(Base):
    __tablename__ = "knowledge_base"
    __table_args__ = (
        CheckConstraint("sync_schedule IN ('MANUAL', 'DAILY')", name="ck_kb_schedule"),
        CheckConstraint("sync_status IN ('NEW', 'SYNCING', 'READY', 'PARTIAL', 'FAILED')", name="ck_kb_status"),
        CheckConstraint("max_file_mb > 0", name="ck_kb_max_file_mb"),
        CheckConstraint("length(description) <= 500", name="ck_kb_description"),
        UniqueConstraint("staging_path", name="uq_kb_staging_path"),
        UniqueConstraint("storage_base", name="uq_kb_storage_base"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")  # DESCRIPTION_MAX in schemas.py
    library_url: Mapped[str] = mapped_column(String(2048))
    site_name: Mapped[str] = mapped_column(String(256), default="")
    library_name: Mapped[str] = mapped_column(String(256), default="")
    drive_id: Mapped[str] = mapped_column(String(256))
    root_item_id: Mapped[str] = mapped_column(String(256))
    staging_path: Mapped[str] = mapped_column(String(1024))  # local folder the sync writes to
    storage_base: Mapped[str] = mapped_column(String(1024))  # final place: folder, s3://, hdfs://
    sync_schedule: Mapped[str] = mapped_column(String(16), default=Schedule.MANUAL)
    sync_time: Mapped[str] = mapped_column(String(5), default="02:00")  # "HH:MM", DAILY only
    sync_days: Mapped[str] = mapped_column(String(13), default="0,1,2,3,4,5,6")  # weekdays, 0 = Monday
    max_file_mb: Mapped[int] = mapped_column(default=100)
    sync_status: Mapped[str] = mapped_column(String(16), default=KbStatus.SYNCING)
    last_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    next_sync_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # When and by whom the settings last changed (syncs don't count: they update the status columns).
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class KbScope(Base):
    __tablename__ = "kb_scope"
    __table_args__ = (
        CheckConstraint("kind IN ('FOLDER', 'FILE')", name="ck_kb_scope_kind"),
        CheckConstraint("mode IN ('INCLUDE', 'EXCLUDE')", name="ck_kb_scope_mode"),
    )

    kb_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("knowledge_base.id", ondelete="CASCADE"), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(256), primary_key=True)  # SharePoint driveItem id
    kind: Mapped[str] = mapped_column(String(8))
    mode: Mapped[str] = mapped_column(String(8))
    path: Mapped[str] = mapped_column(String(2048))  # "/Policies/Credit"; refreshed at each sync


class KbItem(Base):
    __tablename__ = "kb_item"
    __table_args__ = (
        CheckConstraint("kind IN ('FOLDER', 'FILE')", name="ck_kb_item_kind"),
        CheckConstraint(f"status IN {ITEM_STATUSES}", name="ck_kb_item_status"),
        UniqueConstraint("kb_id", "item_id", name="uq_kb_item"),
        Index("ix_kb_item_kb_path", "kb_id", "path"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    kb_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("knowledge_base.id", ondelete="CASCADE"))
    item_id: Mapped[str] = mapped_column(String(256))
    kind: Mapped[str] = mapped_column(String(8))
    name: Mapped[str] = mapped_column(String(512))
    path: Mapped[str] = mapped_column(String(2048))  # in the library: "/Policies/Credit/Policy.pdf"
    size: Mapped[int | None] = mapped_column()
    version_tag: Mapped[str | None] = mapped_column(String(256))  # SharePoint cTag: changes with the content
    modified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # in SharePoint
    status: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(String(1024))
    has_local_copy: Mapped[bool] = mapped_column(default=False)
    synced_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # when its status or content last changed
    # The last sync that saw it in SharePoint (its Unmodified files are listed from here, not stored per sync).
    last_run_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("kb_sync_run.id", ondelete="SET NULL"))


class KbSyncRun(Base):
    __tablename__ = "kb_sync_run"
    __table_args__ = (
        CheckConstraint("trigger IN ('CREATE', 'MANUAL', 'SCHEDULE', 'SETTINGS')", name="ck_kb_run_trigger"),
        CheckConstraint("status IN ('RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED')", name="ck_kb_run_status"),
        Index("ix_kb_sync_run_kb", "kb_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    kb_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("knowledge_base.id", ondelete="CASCADE"))
    trigger: Mapped[str] = mapped_column(String(16))
    started_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))  # None = schedule
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    error: Mapped[str | None] = mapped_column(String(1024))
    added: Mapped[int] = mapped_column(default=0)
    modified: Mapped[int] = mapped_column(default=0)
    unmodified: Mapped[int] = mapped_column(default=0)
    deleted: Mapped[int] = mapped_column(default=0)
    failed: Mapped[int] = mapped_column(default=0)
    skipped: Mapped[int] = mapped_column(default=0)
    blocked: Mapped[int] = mapped_column(default=0)


class KbSyncItem(Base):
    __tablename__ = "kb_sync_item"
    __table_args__ = (CheckConstraint(f"status IN {ITEM_STATUSES}", name="ck_kb_sync_item_status"),)

    run_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("kb_sync_run.id", ondelete="CASCADE"), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(256), primary_key=True)
    path: Mapped[str] = mapped_column(String(2048))
    size: Mapped[int | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(16))
    error: Mapped[str | None] = mapped_column(String(1024))


class KbApprovalFile(Base):
    """One file of a knowledge base's approval evidence. The content is loaded only when asked for."""

    __tablename__ = "kb_approval_file"
    __table_args__ = (Index("ix_kb_approval_file_kb", "kb_id", "uploaded_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    kb_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("knowledge_base.id", ondelete="CASCADE"))
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(128))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
