"""Reading the audit trail. The table itself refuses changes, so there is nothing to write here.

    GET /api/audit   audit.view at the Administration root   a page, newest first;
                     ?q= (actor LAN ID), ?action=, ?node_id=, ?lan_id= (the actor)

Uses the users module's access check (@Can) and user records; nothing imports this router
except app.main.
"""

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import false, select

from app.audit.models import AuditEvent
from app.core.paging import Col, Page, Paging, page_of, page_query, search_any
from app.audit.schemas import AuditEventOut
from app.db.session import Db
from app.users import service as users
from app.users.authorization import Can, Root
from app.users.catalog import ADMIN_SYSTEM, P
from app.users.models import User

router = APIRouter(prefix="/audit", tags=["audit"])


class AuditPageOut(Page[AuditEventOut]):
    actions: list[str] = Field(description="Every action in the trail, for the filter")


AUDIT_SORT = {"at": Col(AuditEvent.at, desc=True), "actor": Col(User.lan_id), "action": Col(AuditEvent.action)}


@router.get("", response_model=AuditPageOut, responses={403: {"description": "Caller lacks audit.view"}})
@Can(P.AUDIT_VIEW, at=Root(ADMIN_SYSTEM))
def list_audit(db: Db, p: Paging, node_id: int | None = None, lan_id: str | None = None,
               action: str | None = None) -> AuditPageOut:
    """A page of the trail (newest first by default). ?q= searches the actor's LAN ID ("system" finds
    the system's own events); ?action=, ?node_id=, ?lan_id= (exactly that actor) filter."""
    query = select(AuditEvent, User.lan_id).outerjoin(User, User.id == AuditEvent.actor_id)
    if node_id is not None:
        query = query.where(AuditEvent.node_id == node_id)
    if lan_id:
        query = query.where(AuditEvent.actor_id == users.require_user(db, lan_id).id)
    if action:
        query = query.where(AuditEvent.action == action)
    if p.search:
        query = query.where(search_any(p, User.lan_id) | (AuditEvent.actor_id.is_(None) if "system".startswith(p.search) else false()))
    rows, total = page_query(db, query, p, AUDIT_SORT, "at", AuditEvent.id.desc())
    actions = list(db.scalars(select(AuditEvent.action).distinct().order_by(AuditEvent.action)))
    items = [AuditEventOut(id=e.id, at=e.at, actor=lan, action=e.action, system=e.system_code, node_id=e.node_id,
                           target_type=e.target_type, target_id=e.target_id, details=e.details or {}) for e, lan in rows]
    return AuditPageOut(**page_of(items, total, p), actions=actions)
