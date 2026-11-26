"""Reading the audit trail. The table itself refuses changes, so there is nothing to write here.

    GET /api/audit   audit.view at the Administration root   newest first;
                     filter by ?node_id=, ?lan_id= (the actor), ?action=

Uses the users module's access check (@Can) and user records; nothing imports this router
except app.main.
"""

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.audit import service
from app.audit.schemas import AuditEventOut
from app.db.session import Db
from app.users import service as users
from app.users.authorization import Can, Root
from app.users.catalog import ADMIN_SYSTEM, P
from app.users.models import User

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=list[AuditEventOut], responses={403: {"description": "Caller lacks audit.view"}})
@Can(P.AUDIT_VIEW, at=Root(ADMIN_SYSTEM))
def list_audit(
    db: Db,
    node_id: int | None = None,
    lan_id: str | None = None,
    action: str | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> list[AuditEventOut]:
    actor_id = users.require_user(db, lan_id).id if lan_id else None
    events = service.list_events(db, node_id=node_id, actor_id=actor_id, action=action, limit=limit)
    ids = {e.actor_id for e in events if e.actor_id is not None}
    lan_ids = dict(db.execute(select(User.id, User.lan_id).where(User.id.in_(ids))).all()) if ids else {}
    return [
        AuditEventOut(id=e.id, at=e.at, actor=lan_ids.get(e.actor_id), action=e.action, system=e.system_code,
                      node_id=e.node_id, target_type=e.target_type, target_id=e.target_id, details=e.details or {})
        for e in events
    ]
