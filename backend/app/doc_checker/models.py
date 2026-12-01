"""The document checker's table.

    doc_check   one check of one file: an upload (source UPLOAD, owned by who uploaded it) or a
                knowledge base's synced file (source KB: one row per file, redone when its content
                changes). Holds the result, so a report is never worked out twice.

A check is PENDING until the worker picks it up, RUNNING while the checker runs, then DONE (it has
a score) or FAILED (error says why). The report is the checker's JSON, with the server-side path
replaced by the file's name; the markdown is what an AI tool would read from the file.
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, utcnow, uuid7


class Source:
    UPLOAD = "UPLOAD"
    KB = "KB"


class CheckStatus:
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    DONE = "DONE"
    FAILED = "FAILED"


class DocCheck(Base):
    __tablename__ = "doc_check"
    __table_args__ = (
        CheckConstraint("source IN ('UPLOAD', 'KB')", name="ck_doc_check_source"),
        CheckConstraint("status IN ('PENDING', 'RUNNING', 'DONE', 'FAILED')", name="ck_doc_check_status"),
        CheckConstraint("(source = 'KB') = (kb_id IS NOT NULL AND item_id IS NOT NULL)", name="ck_doc_check_kb"),
        UniqueConstraint("kb_id", "item_id", name="uq_doc_check_kb_item"),
        Index("ix_doc_check_status", "status", "created_at"),
        Index("ix_doc_check_owner", "created_by_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    source: Mapped[str] = mapped_column(String(8))
    file_name: Mapped[str] = mapped_column(String(512))
    file_type: Mapped[str] = mapped_column(String(8))  # pdf, pptx, pptm
    size: Mapped[int | None]
    status: Mapped[str] = mapped_column(String(8), default=CheckStatus.PENDING)
    score: Mapped[int | None]
    grade: Mapped[str | None] = mapped_column(String(2))
    units: Mapped[int | None]  # pages or slides
    unit_name: Mapped[str | None] = mapped_column(String(16))  # "pages" / "slides"
    report: Mapped[str | None] = mapped_column(Text)  # the checker's JSON
    markdown: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(String(1000))
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))  # uploads only
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # A knowledge base's file: which one, and the content version (cTag) that was checked.
    kb_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("knowledge_base.id", ondelete="CASCADE"))
    item_id: Mapped[str | None] = mapped_column(String(256))
    version_tag: Mapped[str | None] = mapped_column(String(256))
