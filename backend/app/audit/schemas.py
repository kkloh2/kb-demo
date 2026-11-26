from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AuditEventOut(BaseModel):
    id: int
    at: datetime
    actor: str | None = Field(description="LAN ID; None for the system")
    action: str
    system: str | None
    node_id: int | None
    target_type: str | None
    target_id: str | None
    details: dict[str, Any]
