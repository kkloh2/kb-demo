"""Workflow tables. Generic: an instance runs for a subject (subject_type, subject_id) at a hierarchy
node; nothing here refers to approvals or any feature's tables.

    workflow_definition   a flow, e.g. SPACES.DOCUMENT_APPROVAL, for one kind of subject
    workflow_version      its JSON, one row per published version (never changed afterwards)
    workflow_binding      which flow a node (e.g. a space) uses for a kind; none: the kind's default
    workflow_instance     one run of a flow for a subject, pinned to the version it started on
    step_instance         one step reached in one round, and how it ended
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utcnow, uuid7


class WorkflowDefinition(Base):
    """A flow. `kind` is what its steps work on (from its step types), e.g. SPACE_DOCUMENT: a node
    can only use a flow of the kind it needs."""

    __tablename__ = "workflow_definition"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    code: Mapped[str] = mapped_column(String(128), unique=True)
    name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(64), index=True)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class WorkflowVersion(Base):
    """One published version of a flow: the JSON. Never changed; an instance runs on the version it
    started with."""

    __tablename__ = "workflow_version"
    __table_args__ = (UniqueConstraint("workflow_definition_id", "version", name="uq_workflow_version_number"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    workflow_definition_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("workflow_definition.id"))
    version: Mapped[int] = mapped_column(Integer)
    definition: Mapped[dict[str, Any]] = mapped_column(JSON)
    published_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    published_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    workflow: Mapped[WorkflowDefinition] = relationship()


class WorkflowBinding(Base):
    """Which flow a node uses for subjects of a kind. New instances start on its latest version."""

    __tablename__ = "workflow_binding"
    __table_args__ = (UniqueConstraint("node_id", "kind", name="uq_workflow_binding_node_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"))
    kind: Mapped[str] = mapped_column(String(64))
    workflow_definition_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("workflow_definition.id"))
    bound_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    bound_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class InstanceStatus(StrEnum):
    RUNNING = "RUNNING"  # a step is active (waiting for someone)
    COMPLETED = "COMPLETED"  # reached an END; `outcome` says which
    CANCELLED = "CANCELLED"


class WorkflowInstance(Base):
    """One run of a flow for a subject (e.g. an approval request), at a node, on a pinned version."""

    __tablename__ = "workflow_instance"
    __table_args__ = (
        CheckConstraint("status IN ('RUNNING', 'COMPLETED', 'CANCELLED')", name="ck_workflow_instance_status"),
        Index("ix_workflow_instance_subject", "subject_type", "subject_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    workflow_version_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("workflow_version.id"))
    subject_type: Mapped[str] = mapped_column(String(64))  # e.g. APPROVAL_REQUEST
    subject_id: Mapped[str] = mapped_column(String(64))
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"))  # where it runs
    round: Mapped[int] = mapped_column(Integer, default=1)  # goes up when the flow comes back to a step
    current_step: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default=InstanceStatus.RUNNING.value)
    outcome: Mapped[str | None] = mapped_column(String(32))  # the END reached, e.g. APPROVED
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    version: Mapped[WorkflowVersion] = relationship()


class StepStatus(StrEnum):
    ACTIVE = "ACTIVE"  # waiting (for a decision, a resubmission ...)
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class StepInstance(Base):
    """One step reached in one round, and how it ended."""

    __tablename__ = "step_instance"
    __table_args__ = (
        UniqueConstraint("workflow_instance_id", "round", "step_id", name="uq_step_instance_round_step"),
        CheckConstraint("status IN ('ACTIVE', 'COMPLETED', 'CANCELLED')", name="ck_step_instance_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    workflow_instance_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("workflow_instance.id", ondelete="CASCADE"))
    round: Mapped[int] = mapped_column(Integer)
    step_id: Mapped[str] = mapped_column(String(64))
    step_type: Mapped[str] = mapped_column(String(64))  # a registered step type
    status: Mapped[str] = mapped_column(String(16), default=StepStatus.ACTIVE.value)
    outcome: Mapped[str | None] = mapped_column(String(32))  # one of the step type's outcomes
    detail: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)  # e.g. why a check failed
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    instance: Mapped[WorkflowInstance] = relationship()
