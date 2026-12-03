"""Sharing a node with people: picking who (used by Knowledge bases and Spaces).

    resolve(db, lan_id, group, what)   the user or group to share with (never someone without an
                                       Enterprise Data & Knowledge Portal account, never someone inactive)
    all_candidates(db, node)           every active user, then every group, without a role on the node yet
                                       (the caller searches and pages): (type, id, name, detail, size)
    only_viewer(who, roles)            EVERYONE may only be a VIEWER (sharing with everyone makes it public)

Only people with a Enterprise Data & Knowledge Portal account can be picked: they've signed in once, or an administrator
added them. There's no directory search.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import Conflict, InvalidRequest, NotFound
from app.users import access
from app.users.models import GroupKind, GroupMember, HierarchyNode, NodeGrant, User, UserGroup, UserStatus


def resolve(db: Session, lan_id: str | None, group: str | None, what: str) -> access.Principal:
    """`what` names the thing being shared in messages, e.g. "knowledge base"."""
    if (lan_id is None) == (group is None):
        raise InvalidRequest("Choose a user or a group.")
    if lan_id is not None:
        user = db.scalar(select(User).where(User.lan_id == lan_id.strip().lower()))
        if user is None:
            raise NotFound(f"{lan_id} doesn't have a Enterprise Data & Knowledge Portal account yet: they need to sign in once first.")
        if not user.active:
            raise Conflict(f"{user.lan_id} is inactive.")
        return access.Principal(user=user)
    grp = db.scalar(select(UserGroup).where(UserGroup.code == group.strip().upper()))
    if grp is None:
        raise NotFound(f"No group {group}.")
    if grp.kind == GroupKind.ADMINS:
        raise InvalidRequest(f"{grp.name} already has access to every {what}.")
    return access.Principal(group=grp)


def is_everyone(who: access.Principal) -> bool:
    return who.group is not None and who.group.kind == GroupKind.EVERYONE


def only_viewer(who: access.Principal, roles: list[str]) -> None:
    """Sharing with EVERYONE makes something public: read-only, so only VIEWER."""
    if is_everyone(who) and any(r != "VIEWER" for r in roles):
        raise InvalidRequest("Everyone can only be a viewer.")


def principal_of(db: Session, g: NodeGrant) -> access.Principal:
    return (access.Principal(user=db.get(User, g.user_id)) if g.user_id is not None
            else access.Principal(group=db.get(UserGroup, g.group_id)))


def all_candidates(db: Session, node: HierarchyNode) -> list[tuple[str, str, str, str, int | None]]:
    """Every active user, then every group, that has no access to the node yet (the caller searches
    and pages): (type, id, name, detail, size). detail: a user's department, or a group's member
    count in words; size: a group's member count (None for a user)."""
    have_users = select(NodeGrant.user_id).where(NodeGrant.node_id == node.id, NodeGrant.user_id.is_not(None))
    have_groups = select(NodeGrant.group_id).where(NodeGrant.node_id == node.id, NodeGrant.group_id.is_not(None))
    users = db.scalars(select(User).where(User.status == UserStatus.ACTIVE, User.id.not_in(have_users))
                       .order_by(User.display_name)).all()
    groups = db.scalars(select(UserGroup).where(UserGroup.kind.in_([GroupKind.MANAGED, GroupKind.EVERYONE]),
                                                UserGroup.id.not_in(have_groups)).order_by(UserGroup.name)).all()
    sizes = dict(db.execute(select(GroupMember.group_id, func.count()).group_by(GroupMember.group_id)).all())
    active = db.scalar(select(func.count()).select_from(User).where(User.status == UserStatus.ACTIVE)) or 0
    out: list[tuple[str, str, str, str, int | None]] = [
        ("USER", u.lan_id, u.display_name or u.lan_id, u.department or "", None) for u in users]
    for g in groups:
        n = active if g.kind == GroupKind.EVERYONE else sizes.get(g.id, 0)
        out.append(("GROUP", g.code, g.name, "All users" if g.kind == GroupKind.EVERYONE
                    else f"{n} member{'' if n == 1 else 's'}", n))
    return out

