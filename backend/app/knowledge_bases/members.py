"""Sharing a knowledge base: who holds OWNER or VIEWER on its node (app.users grants).

    listed(db, node)                        every grant on the knowledge base, owners first
    candidates(db, node, query)             active users and managed groups to share with (not EVERYONE,
                                            not those who already have access)
    share(db, by, node, who, role)          give a user or group OWNER or VIEWER
    change(db, by, node, grant_id, role)    switch between OWNER and VIEWER
    unshare(db, by, node, grant_id)         remove

Owners (knowledge_bases.manage) and platform administrators (knowledge_bases.create at the root)
share; anyone who can view the knowledge base sees who has access. There is always at least one
OWNER. Only people with a Data Hub account can be picked (signed in once, or added by an
administrator). Every change goes through app.users.access, so it's audited there and a new
member also gets USER at the Knowledge bases root, to open the module.
"""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, InvalidRequest, NotFound
from app.users import access
from app.users.models import GroupKind, GroupMember, HierarchyNode, NodeGrant, User, UserGroup, UserStatus

ROLES = ("OWNER", "VIEWER")
LIMIT = 20  # candidates per search


def listed(db: Session, node: HierarchyNode) -> list[NodeGrant]:
    grants = access.grants_on(db, node)
    return sorted(grants, key=lambda g: (g.role_code != "OWNER", g.id))


def _grant(db: Session, node: HierarchyNode, grant_id: int) -> NodeGrant:
    g = db.get(NodeGrant, grant_id)
    if g is None or g.node_id != node.id:
        raise NotFound("That person or group doesn't have access to this knowledge base.")
    return g


def _owners(db: Session, node: HierarchyNode) -> int:
    return db.scalar(select(func.count()).select_from(NodeGrant)
                     .where(NodeGrant.node_id == node.id, NodeGrant.role_code == "OWNER")) or 0


def _role(role: str) -> str:
    role = (role or "").strip().upper()
    if role not in ROLES:
        raise InvalidRequest("Choose Owner or Viewer.")
    return role


def resolve(db: Session, lan_id: str | None, group: str | None) -> access.Principal:
    if (lan_id is None) == (group is None):
        raise InvalidRequest("Choose a user or a group.")
    if lan_id is not None:
        user = db.scalar(select(User).where(User.lan_id == lan_id.strip().lower()))
        if user is None:
            raise NotFound(f"{lan_id} doesn't have a Data Hub account yet: they need to sign in once first.")
        if not user.active:
            raise Conflict(f"{user.lan_id} is inactive.")
        return access.Principal(user=user)
    grp = db.scalar(select(UserGroup).where(UserGroup.code == group.strip().upper()))
    if grp is None:
        raise NotFound(f"No group {group}.")
    if grp.kind == GroupKind.EVERYONE:
        raise InvalidRequest("A knowledge base can't be shared with everyone. Choose people or a group.")
    return access.Principal(group=grp)


def share(db: Session, by: User, node: HierarchyNode, who: access.Principal, role: str) -> NodeGrant:
    """The caller commits."""
    role = _role(role)
    if db.scalar(select(NodeGrant.id).where(NodeGrant.node_id == node.id, who.match())) is not None:
        raise Conflict(f"{who.label} already has access. Change their role instead.")
    return access.grant(db, by, node, who, role)


def change(db: Session, by: User, node: HierarchyNode, grant_id: int, role: str) -> NodeGrant:
    """Switch a grant between OWNER and VIEWER (removing the old grant, adding the new). The caller commits."""
    role = _role(role)
    g = _grant(db, node, grant_id)
    if g.role_code == role:
        return g
    if g.role_code == "OWNER" and _owners(db, node) <= 1:
        raise Conflict("A knowledge base needs at least one owner. Make someone else an owner first.")
    who = (access.Principal(user=db.get(User, g.user_id)) if g.user_id is not None
           else access.Principal(group=db.get(UserGroup, g.group_id)))
    access.revoke(db, by, g)
    db.flush()
    return access.grant(db, by, node, who, role)


def unshare(db: Session, by: User, node: HierarchyNode, grant_id: int) -> None:
    """The caller commits."""
    g = _grant(db, node, grant_id)
    if g.role_code == "OWNER" and _owners(db, node) <= 1:
        raise Conflict("A knowledge base needs at least one owner. Make someone else an owner before removing this one.")
    access.revoke(db, by, g)


def candidates(db: Session, node: HierarchyNode, query: str) -> list[tuple[str, str, str, str]]:
    """(type, id, name, detail) for active users and managed groups matching the query, minus
    those who already have access: users first, then groups, at most LIMIT."""
    q = f"%{query.strip().lower()}%"
    have_users = select(NodeGrant.user_id).where(NodeGrant.node_id == node.id, NodeGrant.user_id.is_not(None))
    have_groups = select(NodeGrant.group_id).where(NodeGrant.node_id == node.id, NodeGrant.group_id.is_not(None))
    users = db.scalars(
        select(User).where(User.status == UserStatus.ACTIVE, User.id.not_in(have_users),
                           or_(func.lower(User.lan_id).like(q), func.lower(User.display_name).like(q),
                               func.lower(func.coalesce(User.email, "")).like(q)))
        .order_by(User.display_name).limit(LIMIT)).all()
    out = [("USER", u.lan_id, u.display_name or u.lan_id, u.department or "") for u in users]
    room = LIMIT - len(out)
    if room > 0:
        groups = db.scalars(
            select(UserGroup).where(UserGroup.kind == GroupKind.MANAGED, UserGroup.id.not_in(have_groups),
                                    or_(func.lower(UserGroup.code).like(q), func.lower(UserGroup.name).like(q)))
            .order_by(UserGroup.name).limit(room)).all()
        sizes = dict(db.execute(select(GroupMember.group_id, func.count()).where(GroupMember.group_id.in_([g.id for g in groups]))
                                .group_by(GroupMember.group_id)).all())
        out += [("GROUP", g.code, g.name, f"{sizes.get(g.id, 0)} member{'' if sizes.get(g.id, 0) == 1 else 's'}")
                for g in groups]
    return out


