"""Sharing a space: which users and groups hold which roles on its node (app.users grants).

Unlike a knowledge base, one person or group may hold several roles in a space (e.g. MAKER and
CHECKER: stage 2 makes sure nobody decides their own submission). Each role is one grant.

    listed(db, node)                          everyone with a role, grouped by person or group
    set_roles(db, by, node, who, roles)       make their roles exactly these (empty: stop sharing)

Owners (spaces.manage) and platform administrators share, and only they see who has access. There's always at least one OWNER. Sharing with EVERYONE makes the space public: as VIEWER
only. Changes go through app.users.access, so they're audited there.
"""

from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, InvalidRequest
from app.users import access, sharing
from app.users.models import HierarchyNode, NodeGrant, User

ROLES = ("OWNER", "MAKER", "CHECKER", "VIEWER")


@dataclass
class Member:
    principal: access.Principal
    roles: list[str] = field(default_factory=list)
    granted_by_id: int | None = None
    granted_at: datetime | None = None  # the earliest of their grants


def _key(g: NodeGrant) -> tuple[str, int]:
    return ("USER", g.user_id) if g.user_id is not None else ("GROUP", g.group_id)


def listed(db: Session, node: HierarchyNode) -> list[Member]:
    out: dict[tuple[str, int], Member] = {}
    for g in access.grants_on(db, node):
        m = out.get(_key(g))
        if m is None:
            m = out[_key(g)] = Member(sharing.principal_of(db, g), granted_by_id=g.granted_by_id, granted_at=g.granted_at)
        m.roles.append(g.role_code)
        if g.granted_at < m.granted_at:
            m.granted_by_id, m.granted_at = g.granted_by_id, g.granted_at
    for m in out.values():
        m.roles.sort(key=ROLES.index)
    return list(out.values())


def _clean_roles(roles: list[str]) -> list[str]:
    cleaned = []
    for r in roles:
        r = (r or "").strip().upper()
        if r not in ROLES:
            raise InvalidRequest("Roles are Owner, Maker, Checker and Viewer.")
        if r not in cleaned:
            cleaned.append(r)
    return cleaned


def set_roles(db: Session, by: User, node: HierarchyNode, who: access.Principal, roles: list[str], *,
              adding: bool = False) -> None:
    """Make `who`'s roles on the space exactly `roles` (adding and removing grants). `adding`: they
    mustn't have any role yet (sharing with someone new). The caller commits."""
    roles = _clean_roles(roles)
    sharing.only_viewer(who, roles)
    current = {g.role_code: g for g in db.scalars(select(NodeGrant).where(NodeGrant.node_id == node.id, who.match()))}
    if adding:
        if current:
            raise Conflict(f"{who.label} already has access. Change their roles instead.")
        if not roles:
            raise InvalidRequest("Choose at least one role.")
    if "OWNER" in current and "OWNER" not in roles:
        owners = db.scalars(select(NodeGrant.id).where(NodeGrant.node_id == node.id, NodeGrant.role_code == "OWNER")).all()
        if len(owners) <= 1:
            raise Conflict("A space needs at least one owner. Make someone else an owner first.")
    for role, g in current.items():
        if role not in roles:
            access.revoke(db, by, g)
    db.flush()
    for role in roles:
        if role not in current:
            access.grant(db, by, node, who, role)
    db.flush()
