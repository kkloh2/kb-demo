"""Spaces: create, change, (soft) delete, and what each person may do in one.

A space is a SPACE node under the Spaces root (app.users): its name, grants and deletion live
there. Creating one makes the creator its OWNER. Platform administrators (spaces.create at the
root) create spaces and may manage any of them; otherwise each space is managed by its owners.

Who sees which documents (permissions on the space, from its roles):
    spaces.document.view_all        every status (MAKER)
    spaces.document.view_submitted  pending, changes requested, approved, rejected (CHECKER)
    spaces.view                     approved: the published documents (everyone with a role)
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.core.limits import TEXT_MAX as DESCRIPTION_MAX
from app.db.base import utcnow
from app.spaces import metadata
from app.spaces.models import DocumentStatus, Space, SpaceDocument
from app.users import access
from app.users.catalog import P, SystemCode
from app.users.models import HierarchyNode, User

NODE_TYPE = "SPACE"
S = DocumentStatus


# --------------------------------------------------------------------------- lookups


def require_space(db: Session, space_id: uuid.UUID) -> tuple[Space, HierarchyNode]:
    space = db.get(Space, space_id)
    node = db.get(HierarchyNode, space.node_id) if space is not None else None
    if space is None or node is None or node.deleted_at is not None:
        raise NotFound("No such space.")
    return space, node


def node_of(db: Session, space_id: uuid.UUID) -> int:
    """For endpoint guards: the space's node (404 when there's no such space)."""
    return require_space(db, space_id)[1].id


# --------------------------------------------------------------------------- what the caller may do


@dataclass(frozen=True)
class SpaceAccess:
    permissions: frozenset[str]
    platform_admin: bool  # spaces.create at the root: may manage every space

    def has(self, p: str) -> bool:
        return p in self.permissions

    @property
    def manage(self) -> bool:
        return self.has(P.SPACE_MANAGE) or self.platform_admin

    @property
    def upload(self) -> bool:
        return self.has(P.DOC_UPLOAD)

    def visible_statuses(self) -> set[str]:
        statuses: set[str] = set()
        if self.has(P.DOC_VIEW_ALL):
            statuses |= {s.value for s in S}
        if self.has(P.DOC_VIEW_SUBMITTED):
            statuses |= {S.PENDING.value, S.CHANGES_REQUESTED.value, S.APPROVED.value, S.REJECTED.value}
        if self.has(P.SPACE_VIEW) or self.platform_admin:
            statuses.add(S.APPROVED.value)
        return statuses

    @property
    def sees_versions(self) -> bool:
        """Makers and checkers see every version; viewers only the latest approved one."""
        return self.has(P.DOC_VIEW_ALL) or self.has(P.DOC_VIEW_SUBMITTED)

    @property
    def sees_in_progress(self) -> bool:
        return bool(self.visible_statuses() - {S.APPROVED.value})


def is_platform_admin(db: Session, user: User) -> bool:
    return access.can(db, user, P.SPACE_CREATE, access.root_node(db, SystemCode.SPACES).id)


def access_to(db: Session, user: User, node: HierarchyNode) -> SpaceAccess:
    return SpaceAccess(access.permissions_at(db, user, node.id), is_platform_admin(db, user))


def visible(db: Session, user: User) -> list[tuple[Space, HierarchyNode, SpaceAccess]]:
    """Every space the user has a role on (platform admins: every space), newest first."""
    held = {a.node.id: a.permissions for a in access.nodes_of(db, user)}
    admin = is_platform_admin(db, user)
    rows = db.execute(select(Space, HierarchyNode).join(HierarchyNode, HierarchyNode.id == Space.node_id)
                      .where(HierarchyNode.deleted_at.is_(None)).order_by(Space.created_at.desc())).all()
    return [(s, n, SpaceAccess(held.get(n.id, frozenset()), admin)) for s, n in rows
            if admin or P.SPACE_VIEW in held.get(n.id, frozenset())]


def counts(db: Session, items: list[tuple[Space, SpaceAccess]]) -> dict[uuid.UUID, tuple[int, int]]:
    """(published, in progress) documents per space, as the caller sees them."""
    ids = [s.id for s, _ in items]
    found: dict[uuid.UUID, dict[tuple[str, bool], int]] = {}
    if ids:
        approved = SpaceDocument.approved_version.is_not(None)
        for space_id, status, has_approved, n in db.execute(
            select(SpaceDocument.space_id, SpaceDocument.status, approved, func.count())
            .where(SpaceDocument.space_id.in_(ids), SpaceDocument.deleted_at.is_(None))
            .group_by(SpaceDocument.space_id, SpaceDocument.status, approved)
        ):
            found.setdefault(space_id, {})[(status, bool(has_approved))] = n
    out = {}
    for s, a in items:
        statuses = a.visible_statuses()
        by = found.get(s.id, {})
        published = sum(n for (_, ap), n in by.items() if ap) if S.APPROVED.value in statuses else 0
        progress = sum(n for (st, _), n in by.items() if st != S.APPROVED.value and st in statuses)
        out[s.id] = (published, progress)
    return out


# --------------------------------------------------------------------------- changes


def _clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise InvalidRequest("Enter a space name.")
    if len(name) > 128:
        raise InvalidRequest("Keep the name to 128 characters.")
    return name


def _require_unique_name(db: Session, name: str, other_than: int | None = None) -> None:
    root = access.root_node(db, SystemCode.SPACES)
    for node in db.scalars(select(HierarchyNode).where(HierarchyNode.parent_id == root.id,
                                                       HierarchyNode.deleted_at.is_(None))):
        if node.name.casefold() == name.casefold() and node.id != other_than:
            raise Conflict(f"There's already a space called {node.name!r}.")


def _clean_description(description: str) -> str:
    description = (description or "").strip()
    if len(description) > DESCRIPTION_MAX:
        raise InvalidRequest(f"Keep the description to {DESCRIPTION_MAX} characters.")
    return description


def create(db: Session, by: User, *, name: str, description: str, fields: list[tuple[str, str]]) -> Space:
    """Create a space; the creator becomes its owner. Commits."""
    name = _clean_name(name)
    _require_unique_name(db, name)
    root = access.root_node(db, SystemCode.SPACES)
    node = HierarchyNode(system_code=root.system_code, node_type=NODE_TYPE, parent_id=root.id, name=name,
                         created_by_id=by.id)
    db.add(node)
    db.flush()
    space = Space(node_id=node.id, description=_clean_description(description), created_by_id=by.id, updated_by_id=by.id)
    space.created_at = space.updated_at = utcnow()
    db.add(space)
    db.flush()
    metadata.set_space_metadata(db, by, space, fields)
    access.grant(db, by, node, access.Principal(user=by), "OWNER")
    audit.record(db, "space.created", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="space", target_id=str(space.id), node_name=node.name,
                 fields=[label for label, _ in fields])
    db.commit()
    return space


def update(db: Session, by: User, space_id: uuid.UUID, *, name: str | None, description: str | None) -> Space:
    space, node = require_space(db, space_id)
    before = {"name": node.name, "description": space.description}
    if name is not None:
        name = _clean_name(name)
        if name != node.name:
            _require_unique_name(db, name, other_than=node.id)
            node.name = name
    if description is not None:
        space.description = _clean_description(description)
    after = {"name": node.name, "description": space.description}
    if before != after:
        space.updated_at, space.updated_by_id = utcnow(), by.id
        audit.record(db, "space.updated", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                     target_type="space", target_id=str(space.id), node_name=node.name,
                     **{k: {"before": before[k], "after": after[k]} for k in before if before[k] != after[k]})
    db.commit()
    return space


def set_metadata(db: Session, by: User, space_id: uuid.UUID, pairs: list[tuple[str, str]]) -> None:
    space, node = require_space(db, space_id)
    before = {e.field.label: e.value for e in metadata.space_entries(db, space.id)}
    metadata.set_space_metadata(db, by, space, pairs)
    after = {e.field.label: e.value for e in metadata.space_entries(db, space.id)}
    if before != after:
        space.updated_at, space.updated_by_id = utcnow(), by.id
        audit.record(db, "space.metadata_set", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                     target_type="space", target_id=str(space.id), node_name=node.name, before=before, after=after)
    db.commit()


def delete(db: Session, by: User, space_id: uuid.UUID) -> None:
    """Soft delete: the space and its documents are hidden everywhere, everything is kept. Commits."""
    space, node = require_space(db, space_id)
    from app.spaces import approvals  # imports this module

    approvals.cancel_space(db, space, by)
    node.deleted_at = utcnow()
    audit.record(db, "space.deleted", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="space", target_id=str(space.id), node_name=node.name)
    db.commit()
