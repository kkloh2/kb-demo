import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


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


class CheckDetailOut(CheckOut):
    report: dict[str, Any] | None  # the checker's report: checks, caps, units_detail, verdict, stats
    has_markdown: bool


class KbCheckOut(CheckOut):
    item_id: str
