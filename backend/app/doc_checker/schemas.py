import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class CheckOut(BaseModel):
    id: uuid.UUID
    file_name: str
    file_type: str
    size: int | None
    status: str  # PENDING, RUNNING, DONE, FAILED
    score: int | None
    grade: str | None
    units: int | None
    unit_name: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None


class CheckResultOut(BaseModel):
    """One uploaded file's check, worked out now and not stored."""

    file_name: str
    file_type: str
    size: int
    status: str = Field(description="DONE or FAILED")
    score: int | None
    grade: str | None
    units: int | None
    unit_name: str | None
    error: str | None
    report: dict[str, Any] | None = Field(description="The checker's report: checks, caps, units_detail, verdict")
    markdown: str | None = Field(description="The text an AI tool would read")


class CheckDetailOut(CheckOut):
    report: dict[str, Any] | None  # the checker's report: checks, caps, units_detail, verdict, stats
    has_markdown: bool


class KbCheckOut(CheckOut):
    item_id: str
