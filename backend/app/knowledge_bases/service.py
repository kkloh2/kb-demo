"""Creating, changing and deleting knowledge bases. Endpoints check the permissions:

    knowledge_bases.create   at the Knowledge bases root (ADMIN)   resolve a library, browse it, create
    knowledge_bases.view     on the knowledge base (OWNER, VIEWER) see it, its items and sync history
    knowledge_bases.manage   on the knowledge base (OWNER)         change, sync, delete

Each knowledge base is a KNOWLEDGE_BASE node under the system's root; its creator becomes OWNER.
"""

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit import service as audit
from app.core.errors import Conflict, InvalidRequest, NotFound
from app.db.base import utcnow, uuid7
from app.knowledge_bases import source, sync
from app.knowledge_bases.graph import Graph, GraphError, Library, clean_library_url
from app.knowledge_bases.models import KbItem, KbScope, KbStatus, KbSyncRun, KnowledgeBase, Schedule
from app.knowledge_bases.token import TokenUnavailable
from app.users import access, catalog
from app.users.catalog import SystemCode
from app.users.models import HierarchyNode, User

NODE_TYPE = "KNOWLEDGE_BASE"
SCHEDULES = (Schedule.MANUAL, Schedule.DAILY)
_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def clean_days(days: list[int]) -> str:
    picked = sorted({d for d in days if 0 <= d <= 6})
    if not picked:
        raise InvalidRequest("Choose at least one day to sync on.")
    return ",".join(str(d) for d in picked)


def clean_time(value: str) -> str:
    if not _TIME.match(value):
        raise InvalidRequest("Sync time is HH:MM, from 00:00 to 23:59.")
    return value


@dataclass(frozen=True)
class ScopeEntry:
    item_id: str
    kind: str  # FOLDER | FILE
    mode: str  # INCLUDE | EXCLUDE
    path: str


def graph_call(fn, *args):
    """Run a SharePoint call for a request, turning its failures into answers for the user."""
    try:
        return fn(*args)
    except TokenUnavailable as e:
        raise Conflict(str(e)) from None
    except GraphError as e:
        if e.status == 400:
            raise InvalidRequest(e.message) from None
        if e.status == 404:
            raise NotFound("SharePoint can't find that. Check the link.") from None
        if e.status in (401, 403):
            raise Conflict("SharePoint refused access to that library for Data Hub's account.") from None
        raise Conflict(e.message) from None


def resolve(url: str, graph: Graph | None = None) -> Library:
    return graph_call(lambda: (graph or source.client()).resolve_library(url))


def preview(drive_id: str, graph: Graph | None = None):
    return graph_call(lambda: (graph or source.client()).preview(drive_id))


def browse(drive_id: str, item_id: str, graph: Graph | None = None):
    return graph_call(lambda: (graph or source.client()).children(drive_id, item_id))


def require_kb(db: Session, kb_id: uuid.UUID) -> tuple[KnowledgeBase, HierarchyNode]:
    kb = db.get(KnowledgeBase, kb_id)
    node = db.get(HierarchyNode, kb.node_id) if kb is not None else None
    if node is None or kb is None or node.deleted_at is not None:
        raise NotFound(f"No knowledge base {kb_id}.")
    return kb, node


def _clean(name: str, schedule: str, max_file_mb: int, scope: list[ScopeEntry]) -> list[ScopeEntry]:
    if not name.strip():
        raise InvalidRequest("Enter a name.")
    if schedule not in SCHEDULES:
        raise InvalidRequest(f"Sync is one of {', '.join(SCHEDULES)}.")
    if not 1 <= max_file_mb <= 10240:
        raise InvalidRequest("The file size limit is between 1 and 10240 MB.")
    if not any(s.mode == "INCLUDE" for s in scope):
        raise InvalidRequest("Select at least one folder or file.")
    seen: dict[str, ScopeEntry] = {}
    for s in scope:
        if s.kind not in ("FOLDER", "FILE") or s.mode not in ("INCLUDE", "EXCLUDE"):
            raise InvalidRequest("Each selected item is a FOLDER or FILE, INCLUDE or EXCLUDE.")
        seen[s.item_id] = s
    return list(seen.values())


def _set_scope(db: Session, kb_id: uuid.UUID, scope: list[ScopeEntry]) -> None:
    for row in db.scalars(select(KbScope).where(KbScope.kb_id == kb_id)):
        db.delete(row)
    db.flush()
    db.add_all(KbScope(kb_id=kb_id, item_id=s.item_id, kind=s.kind, mode=s.mode, path=s.path) for s in scope)


def create(db: Session, by: User, *, name: str, description: str, library_url: str, schedule: str,
           max_file_mb: int, scope: list[ScopeEntry], sync_time: str = "02:00",
           sync_days: list[int] | None = None, graph: Graph | None = None) -> KnowledgeBase:
    scope = _clean(name, schedule, max_file_mb, scope)
    library = resolve(library_url, graph)
    root = access.root_node(db, SystemCode.KNOWLEDGE_BASES)
    node = HierarchyNode(system_code=root.system_code, node_type=NODE_TYPE, parent_id=root.id,
                         name=name.strip(), created_by_id=by.id)
    db.add(node)
    db.flush()
    kb = KnowledgeBase(
        id=uuid7(), node_id=node.id, description=description.strip(), library_url=clean_library_url(library_url),
        site_name=library.site_name, library_name=library.library_name, drive_id=library.drive_id,
        root_item_id=library.root_item_id, sync_schedule=schedule, max_file_mb=max_file_mb,
        sync_time=clean_time(sync_time), sync_days=clean_days(sync_days if sync_days is not None else list(range(7))),
        sync_status=KbStatus.SYNCING, created_by_id=by.id, updated_by_id=by.id,
    )
    kb.created_at = kb.updated_at = utcnow()  # one moment: never "updated" before it was created
    db.add(kb)
    db.flush()
    _set_scope(db, kb.id, scope)
    access.grant(db, by, node, access.Principal(user=by), "OWNER")
    audit.record(db, "kb.created", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="knowledge_base", target_id=str(kb.id), node_name=node.name,
                 library=kb.library_url, schedule=schedule, selected=len(scope))
    db.commit()
    return kb


def update(db: Session, by: User, kb_id: uuid.UUID, *, name: str | None, description: str | None, schedule: str | None,
           max_file_mb: int | None, scope: list[ScopeEntry] | None, sync_time: str | None = None,
           sync_days: list[int] | None = None) -> tuple[KnowledgeBase, bool]:
    """Change the settings. Returns the knowledge base and whether a sync should follow (the
    selection or the size limit changed)."""
    kb, node = require_kb(db, kb_id)
    new_scope = _clean(name if name is not None else node.name, schedule or kb.sync_schedule,
                       max_file_mb or kb.max_file_mb,
                       scope if scope is not None else [ScopeEntry(s.item_id, s.kind, s.mode, s.path) for s in
                                                        db.scalars(select(KbScope).where(KbScope.kb_id == kb_id))])
    changed: dict[str, object] = {}
    if name is not None and name.strip() != node.name:
        node.name = changed["name"] = name.strip()
    if description is not None and description.strip() != kb.description:
        kb.description = changed["description"] = description.strip()
    if schedule is not None and schedule != kb.sync_schedule:
        kb.sync_schedule = changed["schedule"] = schedule
    if sync_time is not None and clean_time(sync_time) != kb.sync_time:
        kb.sync_time = changed["sync_time"] = sync_time
    if sync_days is not None and clean_days(sync_days) != kb.sync_days:
        kb.sync_days = changed["sync_days"] = clean_days(sync_days)
    if {"schedule", "sync_time", "sync_days"} & changed.keys():
        kb.next_sync_at = sync.next_sync(kb)
    resync = False
    if max_file_mb is not None and max_file_mb != kb.max_file_mb:
        kb.max_file_mb = changed["max_file_mb"] = max_file_mb
        resync = True
    if scope is not None:
        _set_scope(db, kb_id, new_scope)
        changed["selected"] = len(new_scope)
        resync = True
    if changed:
        kb.updated_at, kb.updated_by_id = utcnow(), by.id
        audit.record(db, "kb.updated", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                     target_type="knowledge_base", target_id=str(kb.id), node_name=node.name, **changed)
    db.commit()
    return kb, resync


def delete(db: Session, by: User, kb_id: uuid.UUID) -> None:
    """Delete the knowledge base and its local copies. The node is kept (soft-deleted) for the audit trail."""
    kb, node = require_kb(db, kb_id)
    if sync.is_running(kb_id):
        raise Conflict("A sync is running. Try again when it has finished.")
    node.deleted_at = utcnow()
    audit.record(db, "kb.deleted", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="knowledge_base", target_id=str(kb.id), node_name=node.name)
    db.commit()
    sync.remove_local_copy(kb_id)


def visible(db: Session, user: User) -> list[tuple[KnowledgeBase, HierarchyNode, frozenset[str]]]:
    """Every knowledge base the user may see, with their permissions on it."""
    held = {a.node.id: a.permissions for a in access.nodes_of(db, user)}
    rows = db.execute(
        select(KnowledgeBase, HierarchyNode).join(HierarchyNode, HierarchyNode.id == KnowledgeBase.node_id)
        .where(HierarchyNode.deleted_at.is_(None))
    ).all()
    return [(kb, node, held.get(node.id, frozenset())) for kb, node in rows
            if catalog.P.KB_VIEW in held.get(node.id, frozenset())]


def counts(db: Session, kb_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    """Files per status, per knowledge base."""
    out: dict[int, dict[str, int]] = {k: {} for k in kb_ids}
    if kb_ids:
        for kb_id, status, n in db.execute(
            select(KbItem.kb_id, KbItem.status, func.count()).where(KbItem.kb_id.in_(kb_ids), KbItem.kind == "FILE")
            .group_by(KbItem.kb_id, KbItem.status)
        ):
            out[kb_id][status] = n
    return out


def last_changed(db: Session, kb_ids: list[uuid.UUID]) -> dict[uuid.UUID, object]:
    """When a sync last added, changed or removed a file, per knowledge base."""
    if not kb_ids:
        return {}
    return dict(db.execute(
        select(KbSyncRun.kb_id, func.max(KbSyncRun.finished_at))
        .where(KbSyncRun.kb_id.in_(kb_ids), KbSyncRun.added + KbSyncRun.modified + KbSyncRun.deleted > 0)
        .group_by(KbSyncRun.kb_id)
    ).all())


def items(db: Session, kb_id: uuid.UUID) -> list[KbItem]:
    """The files as they are in SharePoint after the last sync (folders are the sync's own business)."""
    return list(db.scalars(select(KbItem).where(KbItem.kb_id == kb_id, KbItem.kind == "FILE").order_by(KbItem.path)))


def scope_of(db: Session, kb_id: uuid.UUID) -> list[KbScope]:
    return list(db.scalars(select(KbScope).where(KbScope.kb_id == kb_id).order_by(KbScope.path)))


def runs(db: Session, kb_id: uuid.UUID, limit: int = 100) -> list[KbSyncRun]:
    return list(db.scalars(select(KbSyncRun).where(KbSyncRun.kb_id == kb_id)
                           .order_by(KbSyncRun.started_at.desc(), KbSyncRun.id.desc()).limit(limit)))


def node_of(db: Session, kb_id) -> int:
    """The access node of a knowledge base, for @Can(…, at=Param("kb_id", to_node=node_of)).
    NotFound (-> 404) when there's no such knowledge base."""
    try:
        kb_id = kb_id if isinstance(kb_id, uuid.UUID) else uuid.UUID(str(kb_id))
    except ValueError:
        raise NotFound("No such knowledge base.") from None
    return require_kb(db, kb_id)[1].id
