"""Sharing a domain or a data product: who holds OWNER or VIEWER on its node (app.users grants).

    listed(db, node)                        every grant on it, owners first
    candidates(db, node)                    every active user and group without access to it yet
    resolve(db, lan_id, group, node)        the user or group to share with
    share(db, by, node, who, role)          give a user or group OWNER or VIEWER
    change(db, by, node, grant_id, role)    switch between OWNER and VIEWER
    unshare(db, by, node, grant_id)         remove

A domain's OWNER changes it, creates data products in it and manages all of them; its VIEWER sees all
of them (service.py works that out). EVERYONE can only be a VIEWER. The last owner can't be removed or
made a viewer. Every change goes through app.users.access, so it's audited there.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, InvalidRequest, NotFound
from app.users import access, sharing
from app.users.models import HierarchyNode, NodeGrant, User

ROLES = ("OWNER", "VIEWER")


def _what(node: HierarchyNode) -> str:
    return "business domain" if node.node_type == "BUSINESS_DOMAIN" else "data product"


def listed(db: Session, node: HierarchyNode) -> list[NodeGrant]:
    return sorted(access.grants_on(db, node), key=lambda g: (g.role_code != "OWNER", g.id))


def _grant(db: Session, node: HierarchyNode, grant_id: int) -> NodeGrant:
    g = db.get(NodeGrant, grant_id)
    if g is None or g.node_id != node.id:
        raise NotFound(f"That person or group doesn't have access to this {_what(node)}.")
    return g


def _owners(db: Session, node: HierarchyNode) -> int:
    return db.scalar(select(func.count()).select_from(NodeGrant)
                     .where(NodeGrant.node_id == node.id, NodeGrant.role_code == "OWNER")) or 0


def _role(role: str) -> str:
    role = (role or "").strip().upper()
    if role not in ROLES:
        raise InvalidRequest("Choose Owner or Viewer.")
    return role


def resolve(db: Session, lan_id: str | None, group: str | None, node: HierarchyNode) -> access.Principal:
    return sharing.resolve(db, lan_id, group, _what(node))


def share(db: Session, by: User, node: HierarchyNode, who: access.Principal, role: str) -> NodeGrant:
    """The caller commits."""
    role = _role(role)
    sharing.only_viewer(who, [role])
    if db.scalar(select(NodeGrant.id).where(NodeGrant.node_id == node.id, who.match())) is not None:
        raise Conflict(f"{who.label} already has access. Change their role instead.")
    return access.grant(db, by, node, who, role)


def change(db: Session, by: User, node: HierarchyNode, grant_id: int, role: str) -> NodeGrant:
    """Switch a grant between OWNER and VIEWER. The caller commits."""
    role = _role(role)
    g = _grant(db, node, grant_id)
    if g.role_code == role:
        return g
    if g.role_code == "OWNER" and _owners(db, node) <= 1:
        raise Conflict(f"A {_what(node)} needs at least one owner. Make someone else an owner first.")
    who = sharing.principal_of(db, g)
    sharing.only_viewer(who, [role])
    access.revoke(db, by, g)
    db.flush()
    return access.grant(db, by, node, who, role)


def unshare(db: Session, by: User, node: HierarchyNode, grant_id: int) -> None:
    """The caller commits."""
    g = _grant(db, node, grant_id)
    if g.role_code == "OWNER" and _owners(db, node) <= 1:
        raise Conflict(f"A {_what(node)} needs at least one owner. Make someone else an owner before removing this one.")
    access.revoke(db, by, g)


def candidates(db: Session, node: HierarchyNode) -> list[tuple[str, str, str, str, int | None]]:
    return sharing.all_candidates(db, node)
