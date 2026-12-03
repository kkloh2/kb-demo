import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.core.limits import TEXT_MAX
from app.core.paging import Page


class PersonRef(BaseModel):
    lan_id: str
    name: str


class ApprovalOut(BaseModel):
    """A task waiting for the caller's decision."""

    id: uuid.UUID = Field(description="The task (decide with POST /api/approvals/{id}/decision)")
    request_id: uuid.UUID
    kind: str = Field(description='e.g. "SPACE_DOCUMENT"')
    kind_label: str = Field(description='e.g. "Document"')
    title: str
    step: str = Field(description='The review step, e.g. "Review"')
    round: int = Field(description="1, then 2, 3 ... after changes were requested")
    subject_id: str
    subject_version: int | None
    maker: PersonRef | None = Field(description="Who made the subject (e.g. uploaded the version)")
    submitted_by: PersonRef | None = Field(description="Who submitted this round")
    submitted_at: datetime = Field(description="When this round was submitted")
    details: dict[str, Any] = Field(description="The feature's facts, e.g. space_id, space_name, folder, size_bytes")


class KindOut(BaseModel):
    code: str = Field(description='e.g. "SPACE_DOCUMENT"')
    label: str = Field(description='e.g. "Document"')


class ApprovalPageOut(Page[ApprovalOut]):
    kinds: list[KindOut] = Field(description="Every registered approval kind, for the filter")


class DecisionIn(BaseModel):
    decision: str = Field(description="approve, reject or request_changes")
    comment: str = Field(default="", max_length=TEXT_MAX, description="Required unless approving")


class BulkDecisionIn(DecisionIn):
    task_ids: list[uuid.UUID] = Field(min_length=1, max_length=500,
                                      description="All or none; the comment is recorded on each")


class BulkDecisionOut(BaseModel):
    decided: int


class DecisionOut(BaseModel):
    decision: str = Field(description="APPROVED, REJECTED or CHANGES_REQUESTED")
    comment: str | None
    decided_by: PersonRef | None
    decided_at: datetime


class RoundOut(BaseModel):
    round: int
    step: str
    status: str = Field(description="OPEN or CLOSED")
    outcome: str | None = Field(description="APPROVED, REJECTED, CHANGES_REQUESTED or CANCELLED")
    submitted_by: PersonRef | None
    submitted_at: datetime
    decision: DecisionOut | None


class RequestHistoryOut(BaseModel):
    id: uuid.UUID
    status: str = Field(description="PENDING, CHANGES_REQUESTED, APPROVED, REJECTED or CANCELLED")
    subject_version: int | None
    submitted_at: datetime
    completed_at: datetime | None
    rounds: list[RoundOut] = Field(description="Newest first")
