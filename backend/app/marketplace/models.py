"""Marketplace tables.

    mkt_listing           a space or business domain in the Marketplace: one per item, PUBLISHED (its
                          latest approved version is live) or UNPUBLISHED
    mkt_listing_version   a version an owner declared (number and what changed) and submitted for approval
    mkt_subscription      someone's subscription to a listing: requested with a reason, decided by the
                          item's owners; a record only (it grants nothing in the portal)
"""

import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, UTCDateTime, utcnow, uuid7

KINDS = ("DATA", "KNOWLEDGE")  # a business domain (Data Product Catalog) or a space (Knowledge Product Catalog)
VERSION_STATUSES = ("PENDING", "CHANGES_REQUESTED", "APPROVED", "REJECTED", "WITHDRAWN")
SUBSCRIPTION_STATUSES = ("PENDING", "CHANGES_REQUESTED", "APPROVED", "REJECTED", "CANCELLED", "ENDED")
END_REASONS = ("CANCELLED", "REVOKED", "UNPUBLISHED")


class MktListing(Base):
    __tablename__ = "mkt_listing"
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS}", name="ck_mkt_listing_kind"),
        CheckConstraint("status IN ('PUBLISHED', 'UNPUBLISHED')", name="ck_mkt_listing_status"),
        CheckConstraint("(kind = 'KNOWLEDGE' AND space_id IS NOT NULL AND business_domain_id IS NULL) OR "
                        "(kind = 'DATA' AND business_domain_id IS NOT NULL AND space_id IS NULL)", name="ck_mkt_listing_item"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    kind: Mapped[str] = mapped_column(String(16))
    space_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("space.id", ondelete="CASCADE"), unique=True)
    business_domain_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("business_domain.id", ondelete="CASCADE"), unique=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"), index=True)  # the item's node
    status: Mapped[str] = mapped_column(String(16), default="UNPUBLISHED")
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)  # since when it's been published (this time)
    unpublished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    unpublished_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class MktListingVersion(Base):
    """A version of a listing: the latest APPROVED one is live while the listing is published."""

    __tablename__ = "mkt_listing_version"
    __table_args__ = (
        CheckConstraint(f"status IN {VERSION_STATUSES}", name="ck_mkt_listing_version_status"),
        CheckConstraint("length(notes) <= 500", name="ck_mkt_listing_version_notes"),
        Index("ix_mkt_listing_version_listing", "listing_id", "submitted_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    listing_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("mkt_listing.id", ondelete="CASCADE"))
    version: Mapped[str] = mapped_column(String(64))
    notes: Mapped[str] = mapped_column(String(500), default="")  # what changed; TEXT_MAX (app/core/limits.py)
    status: Mapped[str] = mapped_column(String(24), default="PENDING")
    submitted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("approval_request.id"))


class MktSubscription(Base):
    """A subscription: a record only. A process outside the portal acts on approved ones."""

    __tablename__ = "mkt_subscription"
    __table_args__ = (
        CheckConstraint(f"status IN {SUBSCRIPTION_STATUSES}", name="ck_mkt_subscription_status"),
        CheckConstraint(f"end_reason IS NULL OR end_reason IN {END_REASONS}", name="ck_mkt_subscription_end_reason"),
        CheckConstraint("length(reason) <= 500", name="ck_mkt_subscription_reason"),
        Index("ix_mkt_subscription_listing", "listing_id", "status"),
        Index("ix_mkt_subscription_user", "user_id", "requested_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    listing_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("mkt_listing.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    reason: Mapped[str] = mapped_column(String(500))  # TEXT_MAX
    status: Mapped[str] = mapped_column(String(24), default="PENDING")
    version: Mapped[str] = mapped_column(String(64), default="")  # the listing's live version when requested
    requested_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    end_reason: Mapped[str | None] = mapped_column(String(16))
    ended_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    approval_request_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("approval_request.id"))
