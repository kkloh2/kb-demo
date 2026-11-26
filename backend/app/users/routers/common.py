"""Pieces shared by the users module's routers."""

from typing import Annotated

from fastapi import Path
from sqlalchemy.orm import Session

from app.users.catalog import ADMIN_SYSTEM
from app.users.authorization import Root
from app.users.models import HierarchyNode, NodeGrant, User, UserGroup
from app.users.schemas import GrantOut, UserOut

LanId = Annotated[str, Path(min_length=1, max_length=64, description="LAN ID (case-insensitive)")]
GroupCode = Annotated[str, Path(min_length=1, max_length=64, description='e.g. "RISK_MANAGERS" (case-insensitive)')]

ADMINISTRATION = Root(ADMIN_SYSTEM)
FORBIDDEN_403 = {403: {"description": "Caller lacks the required permission"}}


def user_out(u: User) -> UserOut:
    return UserOut(
        lan_id=u.lan_id, display_name=u.display_name, email=u.email, department=u.department, title=u.title, status=u.status,
        deactivated_at=u.deactivated_at, last_login_at=u.last_login_at, created_at=u.created_at,
    )


def grant_fields(db: Session, g: NodeGrant, node: HierarchyNode | None = None) -> dict:
    node = node or db.get(HierarchyNode, g.node_id)
    if g.user_id is not None:
        u = db.get(User, g.user_id)
        principal = {"principal_type": "USER", "principal": u.lan_id, "principal_name": u.display_name}
    else:
        grp = db.get(UserGroup, g.group_id)
        principal = {"principal_type": "GROUP", "principal": grp.code, "principal_name": grp.name}
    by = db.get(User, g.granted_by_id) if g.granted_by_id else None
    return {
        "id": g.id, "node_id": g.node_id, "system": g.system_code, "node_type": g.node_type,
        "node_name": node.name if node else "", "role": g.role_code, **principal, "source": g.source,
        "granted_by": by.lan_id if by else None, "granted_at": g.granted_at, "expires_at": g.expires_at,
    }


def grant_out(db: Session, g: NodeGrant) -> GrantOut:
    return GrantOut(**grant_fields(db, g))
