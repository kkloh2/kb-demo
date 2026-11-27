"""Knowledge base endpoints.

    GET    /api/knowledge-bases                       knowledge_bases.use (root)    the ones you can see
    POST   /api/knowledge-bases/resolve               knowledge_bases.create (root) the library a link points to
    GET    /api/knowledge-bases/preview               knowledge_bases.create (root) a library's name and top level (?drive_id)
    GET    /api/knowledge-bases/browse                knowledge_bases.create (root) one page of a folder (?drive_id&item_id[&cursor])
    POST   /api/knowledge-bases                       knowledge_bases.create (root) create; the first sync starts
    GET    /api/knowledge-bases/{id}                  knowledge_bases.view          details and the selection
    GET    /api/knowledge-bases/{id}/browse           knowledge_bases.manage        one page of a folder (?item_id[&cursor])
    PATCH  /api/knowledge-bases/{id}                  knowledge_bases.manage        change; a new selection or limit re-syncs
    DELETE /api/knowledge-bases/{id}                  knowledge_bases.manage        delete it and its local copies
    POST   /api/knowledge-bases/{id}/sync             knowledge_bases.manage        sync now (202)
    GET    /api/knowledge-bases/{id}/items            knowledge_bases.view          the files, as in SharePoint after the last sync
    GET    /api/knowledge-bases/{id}/items/{item_id}/file  knowledge_bases.view     a synced file's local copy, to view inline
    GET    /api/knowledge-bases/{id}/runs             knowledge_bases.view          sync history, newest first
    GET    /api/knowledge-bases/{id}/runs/{run_id}    knowledge_bases.view          one sync's report
"""

from typing import Annotated

import mimetypes
import urllib.parse
import uuid

from fastapi import APIRouter, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.auth.dependencies import CurrentUser
from app.core.config import get_settings
from app.core.errors import Conflict, Forbidden, NotFound
from app.db.session import Db
from app.knowledge_bases import service, source, sync
from app.knowledge_bases import storage
from app.knowledge_bases.models import KbItem, KbSyncItem, KbSyncRun, KnowledgeBase
from app.knowledge_bases.schemas import (
    BrowsePageOut,
    EntryOut,
    ItemOut,
    KbDetailOut,
    KbIn,
    KbListOut,
    KbOut,
    KbPatch,
    LibraryOut,
    PreviewOut,
    ResolveIn,
    RunDetailOut,
    RunItemOut,
    RunOut,
    ScopeOut,
)
from app.users import access
from app.users import service as users
from app.users.authorization import Can, Param, Root
from app.users.catalog import P, SystemCode
from app.users.models import HierarchyNode, User

router = APIRouter(prefix="/knowledge-bases", tags=["knowledge bases"])
ROOT = Root(SystemCode.KNOWLEDGE_BASES)
KB = Param("kb_id", to_node=service.node_of)  # the knowledge base's UUID -> its access node
DENIED = {403: {"description": "Caller lacks the permission"}}
MISSING = {404: {"description": "No such knowledge base"}}


def _lan(db, user_id: int | None) -> str | None:
    u = db.get(User, user_id) if user_id else None
    return u.lan_id if u else None


def _kb_fields(db, kb: KnowledgeBase, node: HierarchyNode, perms, files: dict[str, int], changed=None) -> dict:
    return dict(
        id=kb.id, node_id=node.id, name=node.name, staging_path=kb.staging_path, storage_base=kb.storage_base, description=kb.description, library_url=kb.library_url,
        library_name=kb.library_name, site_name=kb.site_name, sync_schedule=kb.sync_schedule,
        sync_time=kb.sync_time, sync_days=[int(d) for d in kb.sync_days.split(",") if d],
        timezone=get_settings().knowledge_base_timezone,
        max_file_mb=kb.max_file_mb, sync_status=kb.sync_status, running=sync.is_running(kb.id),
        last_sync_at=kb.last_sync_at, last_changed_at=changed, next_sync_at=kb.next_sync_at, created_by=_lan(db, kb.created_by_id),
        created_at=kb.created_at, updated_by=_lan(db, kb.updated_by_id), updated_at=kb.updated_at, files=files, permissions=sorted(perms),
    )


def _detail(db, kb_id: uuid.UUID, me: User) -> KbDetailOut:
    kb, node = service.require_kb(db, kb_id)
    perms = access.permissions_at(db, me, node.id)
    return KbDetailOut(
        **_kb_fields(db, kb, node, perms, service.counts(db, [kb_id])[kb_id], service.last_changed(db, [kb_id]).get(kb_id)),
        drive_id=kb.drive_id, root_item_id=kb.root_item_id,
        scope=[ScopeOut(item_id=s.item_id, kind=s.kind, mode=s.mode, path=s.path) for s in service.scope_of(db, kb_id)],
    )


def _entries(entries) -> list[EntryOut]:
    return [EntryOut(item_id=e.item_id, name=e.name, kind="FOLDER" if e.is_folder else "FILE", size=e.size,
                     modified_at=e.modified_at, child_count=e.child_count)
            for e in sorted(entries, key=lambda e: (not e.is_folder, e.name.lower()))]


def _scope(body) -> list[service.ScopeEntry]:
    return [service.ScopeEntry(s.item_id, s.kind, s.mode, s.path) for s in body]


def _run_out(db, r: KbSyncRun) -> dict:
    return dict(id=r.id, trigger=r.trigger, started_by=_lan(db, r.started_by_id), started_at=r.started_at,
                finished_at=r.finished_at, status=r.status, error=r.error, added=r.added, modified=r.modified,
                unmodified=r.unmodified, deleted=r.deleted, failed=r.failed, skipped=r.skipped, blocked=r.blocked)


# --------------------------------------------------------------------------- list and create


@router.get("", response_model=KbListOut, responses=DENIED)
@Can(P.KB_USE, at=ROOT)
def list_kbs(db: Db, p: CurrentUser) -> KbListOut:
    me = users.actor(db, p.lan_id)
    rows = service.visible(db, me)
    ids = [kb.id for kb, _, _ in rows]
    files = service.counts(db, ids)
    changed = service.last_changed(db, ids)
    root = access.root_node(db, SystemCode.KNOWLEDGE_BASES)
    return KbListOut(
        can_create=access.can(db, me, P.KB_CREATE, root.id),
        staging_roots=storage.staging_roots(), storage_roots=storage.storage_roots(),
        copy_mode=get_settings().knowledge_base_copy_mode, view_from=get_settings().knowledge_base_view_from,
        mock=source.is_mock(),
        timezone=get_settings().knowledge_base_timezone,
        items=[KbOut(**_kb_fields(db, kb, node, perms, files[kb.id], changed.get(kb.id))) for kb, node, perms in rows],
    )


@router.post("/resolve", response_model=LibraryOut, responses={**DENIED, 422: {"description": "Not a library link"}})
@Can(P.KB_CREATE, at=ROOT)
def resolve_library(body: ResolveIn) -> LibraryOut:
    lib = service.resolve(body.url)
    return LibraryOut(drive_id=lib.drive_id, root_item_id=lib.root_item_id, library_name=lib.library_name,
                      site_name=lib.site_name, web_url=lib.web_url)


@router.get("/preview", response_model=PreviewOut, responses=DENIED)
@Can(P.KB_CREATE, at=ROOT)
def preview_library(drive_id: Annotated[str, Query(min_length=1)]) -> PreviewOut:
    p = service.preview(drive_id)
    return PreviewOut(drive_id=p.drive_id, root_item_id=p.root_item_id, library_name=p.library_name,
                      site_name=p.site_name, web_url=p.web_url, folders=p.folders, files=p.files)


@router.get("/browse", response_model=BrowsePageOut, responses=DENIED)
@Can(P.KB_CREATE, at=ROOT)
def browse_library(drive_id: Annotated[str, Query(min_length=1)], item_id: Annotated[str, Query(min_length=1)],
                   cursor: str | None = None) -> BrowsePageOut:
    """One page of a folder: open a folder without a cursor, then pass `next` back for more."""
    entries, nxt = service.browse(drive_id, item_id, cursor)
    return BrowsePageOut(items=_entries(entries), next=nxt)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=KbDetailOut, responses=DENIED)
@Can(P.KB_CREATE, at=ROOT)
def create_kb(body: KbIn, db: Db, p: CurrentUser, response: Response) -> KbDetailOut:
    me = users.actor(db, p.lan_id)
    kb = service.create(db, me, name=body.name, description=body.description, library_url=body.library_url,
                        schedule=body.sync_schedule, max_file_mb=body.max_file_mb, scope=_scope(body.scope),
                        sync_time=body.sync_time, sync_days=body.sync_days,
                        staging_path=body.staging_path, storage_base=body.storage_base)
    sync.start(kb.id, "CREATE", me.id)
    response.headers["Location"] = f"/api/knowledge-bases/{kb.id}"
    db.expire_all()
    return _detail(db, kb.id, me)


# --------------------------------------------------------------------------- one knowledge base


@router.get("/{kb_id}", response_model=KbDetailOut, responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def get_kb(kb_id: uuid.UUID, db: Db, p: CurrentUser) -> KbDetailOut:
    return _detail(db, kb_id, users.actor(db, p.lan_id))


@router.get("/{kb_id}/browse", response_model=BrowsePageOut, responses={**DENIED, **MISSING})
@Can(P.KB_MANAGE, at=KB)
def browse_kb(kb_id: uuid.UUID, db: Db, item_id: str | None = None, cursor: str | None = None) -> BrowsePageOut:
    kb, _ = service.require_kb(db, kb_id)
    entries, nxt = service.browse(kb.drive_id, item_id or kb.root_item_id, cursor)
    return BrowsePageOut(items=_entries(entries), next=nxt)


@router.patch("/{kb_id}", response_model=KbDetailOut, responses={**DENIED, **MISSING})
@Can(P.KB_MANAGE, at=KB)
def update_kb(kb_id: uuid.UUID, body: KbPatch, db: Db, p: CurrentUser) -> KbDetailOut:
    me = users.actor(db, p.lan_id)
    if (body.staging_path is not None or body.storage_base is not None) and not access.can(
            db, me, P.KB_CREATE, access.root_node(db, SystemCode.KNOWLEDGE_BASES).id):
        raise Forbidden("Only platform administrators can change where a knowledge base's files are kept.")
    _, resync = service.update(db, me, kb_id, name=body.name, description=body.description,
                               schedule=body.sync_schedule, max_file_mb=body.max_file_mb,
                               scope=_scope(body.scope) if body.scope is not None else None,
                               sync_time=body.sync_time, sync_days=body.sync_days,
                               staging_path=body.staging_path, storage_base=body.storage_base)
    if resync and not sync.is_running(kb_id):
        sync.start(kb_id, "SETTINGS", me.id)
    db.expire_all()
    return _detail(db, kb_id, me)


@router.delete("/{kb_id}", status_code=status.HTTP_204_NO_CONTENT, responses={**DENIED, **MISSING})
@Can(P.KB_MANAGE, at=KB)
def delete_kb(kb_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.delete(db, users.actor(db, p.lan_id), kb_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{kb_id}/sync", status_code=status.HTTP_202_ACCEPTED, response_model=KbDetailOut,
             responses={**DENIED, **MISSING, 409: {"description": "Already syncing"}})
@Can(P.KB_MANAGE, at=KB)
def sync_now(kb_id: uuid.UUID, db: Db, p: CurrentUser) -> KbDetailOut:
    me = users.actor(db, p.lan_id)
    service.require_kb(db, kb_id)
    sync.start(kb_id, "MANUAL", me.id)
    db.expire_all()
    return _detail(db, kb_id, me)


@router.get("/{kb_id}/items", response_model=list[ItemOut], responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def list_items(kb_id: uuid.UUID, db: Db) -> list[ItemOut]:
    kb, _ = service.require_kb(db, kb_id)
    return [ItemOut(item_id=i.item_id, kind=i.kind, name=i.name, path=i.path, size=i.size, modified_at=i.modified_at,
                    status=i.status, error=i.error, synced_at=i.synced_at, has_local_copy=i.has_local_copy,
                    location=storage.join(kb.storage_base, i.path))
            for i in service.items(db, kb_id)]


@router.get("/{kb_id}/items/{item_id}/file", response_class=StreamingResponse, responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def item_file(kb_id: uuid.UUID, item_id: str, db: Db) -> StreamingResponse:
    """A synced file to show inline, read from staging or from storage (DATAHUB_KNOWLEDGE_BASE_VIEW_FROM)."""
    kb, _ = service.require_kb(db, kb_id)
    item = db.scalar(select(KbItem).where(KbItem.kb_id == kb_id, KbItem.item_id == item_id, KbItem.kind == "FILE"))
    if item is None or not item.has_local_copy:
        raise NotFound("That file has no synced copy.")
    try:
        if get_settings().knowledge_base_view_from == "storage":
            body = storage.target_for(kb.storage_base).open(item.path)
        else:
            body = storage.StagingArea(kb.staging_path).open(item.path)
    except storage.StorageError as e:
        raise Conflict(str(e)) from None

    def chunks():
        with body:
            while chunk := body.read(1024 * 1024):
                yield chunk

    media = mimetypes.guess_type(item.name)[0] or "application/octet-stream"
    disposition = f"inline; filename*=utf-8''{urllib.parse.quote(item.name)}"
    return StreamingResponse(chunks(), media_type=media, headers={"Content-Disposition": disposition})


@router.get("/{kb_id}/runs", response_model=list[RunOut], responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def list_runs(kb_id: uuid.UUID, db: Db) -> list[RunOut]:
    service.require_kb(db, kb_id)
    return [RunOut(**_run_out(db, r)) for r in service.runs(db, kb_id)]


@router.get("/{kb_id}/runs/{run_id}", response_model=RunDetailOut, responses={**DENIED, **MISSING})
@Can(P.KB_VIEW, at=KB)
def get_run(kb_id: uuid.UUID, run_id: uuid.UUID, db: Db) -> RunDetailOut:
    r = db.get(KbSyncRun, run_id)
    if r is None or r.kb_id != kb_id:
        raise NotFound(f"No sync {run_id} for this knowledge base.")
    # A sync stores only its changes. Its Unmodified files are the ones it was the last sync to see
    # (so an older sync shows its changes only; its counts still include everything).
    changed = db.scalars(select(KbSyncItem).where(KbSyncItem.run_id == run_id))  # files only
    unmodified = db.scalars(select(KbItem).where(KbItem.kb_id == kb_id, KbItem.kind == "FILE",
                                                 KbItem.last_run_id == run_id, KbItem.status == "UNMODIFIED"))
    base = db.get(KnowledgeBase, kb_id).storage_base
    items = [RunItemOut(item_id=i.item_id, path=i.path, location=storage.join(base, i.path), size=i.size,
                        status=i.status, error=i.error) for i in changed]
    items += [RunItemOut(item_id=i.item_id, path=i.path, location=storage.join(base, i.path), size=i.size,
                         status="UNMODIFIED", error=None) for i in unmodified]
    return RunDetailOut(**_run_out(db, r), items=sorted(items, key=lambda i: i.path))
