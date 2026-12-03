"""Knowledge bases connected to a space: read-only there, next to the space's own uploaded documents
(which still go through approval). Its owners and platform administrators connect and disconnect them.

    connected(db, user, space)          the live connections, each with whether the user may open it
    candidates(db, user, space, query)  knowledge bases the user can open that aren't connected yet
    connect(db, by, space, node, kb_id) only one the person connecting can open themselves
    disconnect(db, by, space, node, kb_id)

Connecting shares nothing: opening a connected knowledge base's files goes through the knowledge
base's own endpoints, which need access to that knowledge base. Space members without it see that
it's connected but can't open it. One knowledge base may be connected to many spaces; a deleted
knowledge base (or space) drops out of the lists.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import Conflict, Forbidden, NotFound
from app.knowledge_bases import service as kbs
from app.knowledge_bases.models import KnowledgeBase
from app.spaces.models import Space, SpaceKnowledgeBase
from app.users.catalog import P, SystemCode
from app.users.models import HierarchyNode, User

@dataclass
class Connected:
    link: SpaceKnowledgeBase
    kb: KnowledgeBase
    node: HierarchyNode
    files: int
    can_open: bool  # the user can view the knowledge base itself


def _files(counts: dict[str, int]) -> int:
    return sum(n for status, n in counts.items() if status != "DELETED")


def connected(db: Session, user: User, space: Space) -> list[Connected]:
    rows = db.execute(
        select(SpaceKnowledgeBase, KnowledgeBase, HierarchyNode)
        .join(KnowledgeBase, KnowledgeBase.id == SpaceKnowledgeBase.kb_id)
        .join(HierarchyNode, HierarchyNode.id == KnowledgeBase.node_id)
        .where(SpaceKnowledgeBase.space_id == space.id, HierarchyNode.deleted_at.is_(None))
    ).all()
    counts = kbs.counts(db, [kb.id for _, kb, _ in rows])
    admin = kbs.is_platform_admin(db, user)
    return [Connected(link, kb, node, _files(counts[kb.id]), P.KB_VIEW in kbs.permissions_on(db, user, node, admin))
            for link, kb, node in rows]


def candidates(db: Session, user: User, space: Space) -> list[tuple[KnowledgeBase, HierarchyNode]]:
    """Knowledge bases the user can open that aren't connected yet (the caller searches and pages)."""
    have = set(db.scalars(select(SpaceKnowledgeBase.kb_id).where(SpaceKnowledgeBase.space_id == space.id)))
    return [(kb, node) for kb, node, _ in kbs.visible(db, user) if kb.id not in have]


def connect(db: Session, by: User, space: Space, node: HierarchyNode, kb_id: uuid.UUID) -> SpaceKnowledgeBase:
    """The caller commits."""
    try:
        kb, kb_node = kbs.require_kb(db, kb_id)
    except NotFound:
        raise NotFound("No such knowledge base.") from None
    if P.KB_VIEW not in kbs.permissions_on(db, by, kb_node):
        raise Forbidden("You can only connect knowledge bases you can open.")
    if db.scalar(select(SpaceKnowledgeBase.id).where(SpaceKnowledgeBase.space_id == space.id,
                                                     SpaceKnowledgeBase.kb_id == kb.id)) is not None:
        raise Conflict(f"{kb_node.name} is already connected to this space.")
    link = SpaceKnowledgeBase(space_id=space.id, kb_id=kb.id, connected_by_id=by.id)
    db.add(link)
    db.flush()
    audit.record(db, "space.kb_connected", actor_id=by.id, system_code=SystemCode.SPACES, node_id=node.id,
                 target_type="knowledge_base", target_id=str(kb.id), space_name=node.name, kb_name=kb_node.name)
    return link


def disconnect(db: Session, by: User, space: Space, node: HierarchyNode, kb_id: uuid.UUID) -> None:
    """The caller commits."""
    link = db.scalar(select(SpaceKnowledgeBase).where(SpaceKnowledgeBase.space_id == space.id,
                                                      SpaceKnowledgeBase.kb_id == kb_id))
    if link is None:
        raise NotFound("That knowledge base isn't connected to this space.")
    kb = db.get(KnowledgeBase, kb_id)
    kb_node = db.get(HierarchyNode, kb.node_id) if kb else None
    db.delete(link)
    audit.record(db, "space.kb_disconnected", actor_id=by.id, system_code=SystemCode.SPACES, node_id=node.id,
                 target_type="knowledge_base", target_id=str(kb_id), space_name=node.name,
                 kb_name=kb_node.name if kb_node else None)

