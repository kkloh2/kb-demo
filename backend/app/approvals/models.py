"""Approvals: requests for a decision on something a feature submits (e.g. a space's document).

    approval_request    one per submission of a subject (kind + subject_id); continues through rounds
                        while changes are requested, ends APPROVED, REJECTED or CANCELLED
    approval_task       one per round: what the deciders see. OPEN until someone decides it
    approval_decision   the decision on a task, with its comment

Requests run on a workflow (app.workflows): the flow the space uses for the kind. Each review
step it reaches opens a task; the decision moves the flow on (to another review, back to the
maker, or to an END).

Who may decide a task: active users holding `task.role_code` at `task.node_id` (directly or through
a group, read live from app.users) and, when the step names one, in `task.group_id`; except the
request's maker, anyone who submitted one of its rounds, and anyone who decided an earlier step of
the same round. Nothing is stored per person, so a role change counts straight away.

Request statuses:
    PENDING ──decide──> APPROVED | REJECTED
       ^  └───────────> CHANGES_REQUESTED ──resubmit (next round)──┘
    PENDING | CHANGES_REQUESTED ──cancel──> CANCELLED (the subject went away)

A round has one task per review step the flow reaches (several for multi-level reviews).
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utcnow, uuid7


class RequestStatus(StrEnum):
    PENDING = "PENDING"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"  # back with the maker; resubmitting is the next round
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


OPEN_REQUEST = (RequestStatus.PENDING.value, RequestStatus.CHANGES_REQUESTED.value)


class Decision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    CHANGES_REQUESTED = "CHANGES_REQUESTED"


class TaskStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"  # decided, or its request was cancelled (outcome says which)


class ApprovalRequest(Base):
    __tablename__ = "approval_request"
    __table_args__ = (
        CheckConstraint("status IN ('PENDING', 'CHANGES_REQUESTED', 'APPROVED', 'REJECTED', 'CANCELLED')",
                        name="ck_approval_request_status"),
        Index("ix_approval_request_subject", "kind", "subject_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    kind: Mapped[str] = mapped_column(String(64))  # a registered ApprovalKind, e.g. SPACE_DOCUMENT
    subject_id: Mapped[str] = mapped_column(String(64))  # the feature's id for what is decided
    subject_version: Mapped[int | None] = mapped_column(Integer)  # e.g. the document version submitted
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"))  # where it lives (e.g. the space)
    title: Mapped[str] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(24), default=RequestStatus.PENDING.value)
    round: Mapped[int] = mapped_column(Integer, default=1)
    # Who made the subject (e.g. uploaded the version). They never decide it.
    maker_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    submitted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))  # the first round
    submitted_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # The latest round's submitter (they never decide it either).
    last_submitted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    last_submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    workflow_instance_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("workflow_instance.id"))
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    # What lists show without looking anything else up (the feature's facts: space, folder, size ...).
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ApprovalTask(Base):
    __tablename__ = "approval_task"
    __table_args__ = (
        CheckConstraint("status IN ('OPEN', 'CLOSED')", name="ck_approval_task_status"),
        Index("ix_approval_task_open", "status", "node_id"),
        Index("ix_approval_task_request", "request_id", "round"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("approval_request.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    name: Mapped[str] = mapped_column(String(128), default="Review")  # the step's name
    step_instance_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("step_instance.id"))
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"))  # deciders hold `role_code` here
    role_code: Mapped[str] = mapped_column(String(32))
    group_id: Mapped[int | None] = mapped_column(ForeignKey("user_group.id"))  # ... and belong to it, if set
    status: Mapped[str] = mapped_column(String(16), default=TaskStatus.OPEN.value)
    outcome: Mapped[str | None] = mapped_column(String(24))  # a Decision, or CANCELLED
    submitted_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))  # this round
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    request: Mapped[ApprovalRequest] = relationship()


class ApprovalDecision(Base):
    __tablename__ = "approval_decision"
    __table_args__ = (
        CheckConstraint("decision IN ('APPROVED', 'REJECTED', 'CHANGES_REQUESTED')", name="ck_approval_decision_decision"),
        Index("ix_approval_decision_request", "request_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    task_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("approval_task.id", ondelete="CASCADE"), unique=True)
    request_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("approval_request.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    decision: Mapped[str] = mapped_column(String(24))
    comment: Mapped[str | None] = mapped_column(Text)
    decided_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    decided_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
