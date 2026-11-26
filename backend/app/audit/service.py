"""Writing to and reading the audit trail.

Events are added to the caller's transaction, so they are saved exactly when the change is.
Put names (of groups, nodes, roles) in `details` too, so an event still reads correctly after
the thing it describes is renamed or deleted.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.models import AuditEvent


def record(
    db: Session,
    action: str,
    *,
    actor_id: int | None = None,
    system_code: str | None = None,
    node_id: int | None = None,
    target_type: str | None = None,
    target_id: str | int | None = None,
    **details: Any,
) -> AuditEvent:
    """Add an event. `actor_id` None means the system did it. The caller commits."""
    event = AuditEvent(
        actor_id=actor_id,
        action=action,
        system_code=system_code,
        node_id=node_id,
        target_type=target_type,
        target_id=None if target_id is None else str(target_id),
        details=details,
    )
    db.add(event)
    return event


def list_events(
    db: Session, *, node_id: int | None = None, actor_id: int | None = None, action: str | None = None, limit: int = 200
) -> list[AuditEvent]:
    """Newest first."""
    q = select(AuditEvent)
    if node_id is not None:
        q = q.where(AuditEvent.node_id == node_id)
    if actor_id is not None:
        q = q.where(AuditEvent.actor_id == actor_id)
    if action:
        q = q.where(AuditEvent.action == action)
    return list(db.scalars(q.order_by(AuditEvent.at.desc(), AuditEvent.id.desc()).limit(limit)))
