"""Syncing a knowledge base: crawl the selected folders and files, download what's new or changed,
remove what's gone, and record what happened to every item.

    start(kb_id, trigger, by)   start a sync in a background thread (or inline in tests);
                                refused (Conflict) while one is already running for that knowledge base
    run(kb_id, trigger, by)     the sync itself, in its own database session

What's in the selection: the closest kb_scope entry at or above an item decides (INCLUDE or
EXCLUDE); with none, the item is out. An entry on the library's root (path "") takes the whole
library, including folders and files added at its top level later. Folders are only opened when they are in, or when something
selected lies below them.

Each file is compared with what was synced before by its cTag, which changes with the content:
    new                         -> downloaded -> ADDED
    changed, moved or renamed   -> downloaded -> MODIFIED (the old local copy is replaced)
    same                        -> UNMODIFIED
    over the size limit         -> SKIPPED (no local copy)
    403 (or 401 after a refresh)-> BLOCKED
    any other error             -> FAILED (the previous local copy is kept; tried again next sync)
    not seen any more           -> DELETED (local copy removed), unless its folder couldn't be read

The sync only deals with the knowledge base's staging folder (staging_path): downloads go there and
deletions happen there; it's kept as a mirror of the selection. Copying staging to the storage
base is a separate, downstream step (copy.py), run after the sync only when
DATAHUB_KNOWLEDGE_BASE_COPY_MODE=after_sync.

After a sync that didn't fail, the hooks registered with hooks.on_synced() run (app.main wires them).

Work is committed file by file, so a long sync never holds the database's write lock for long.
"""

import logging
import threading
import uuid
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.audit import service as audit
from app.core.config import get_settings
from app.core.errors import Conflict
from app.db.base import utcnow
from app.db.session import new_session
from app.knowledge_bases import copy, hooks, source
from app.knowledge_bases.graph import Entry, Graph, GraphError
from app.knowledge_bases.models import (
    KbItem,
    KbScope,
    KbStatus,
    KbSyncItem,
    KbSyncRun,
    KnowledgeBase,
    Schedule,
)
from app.knowledge_bases.storage import StagingArea, StorageError
from app.knowledge_bases.token import TokenUnavailable
from app.users.models import HierarchyNode

log = logging.getLogger("datahub")

_running: set[int] = set()
_lock = threading.Lock()


def is_running(kb_id: uuid.UUID) -> bool:
    with _lock:
        return kb_id in _running


def next_sync(kb: KnowledgeBase, after=None):
    """When the knowledge base's next scheduled sync is due (UTC), or None for MANUAL. DAILY runs
    at sync_time on each of sync_days, read on settings.knowledge_base_timezone's clock."""
    if kb.sync_schedule != Schedule.DAILY:
        return None
    tz = ZoneInfo(get_settings().knowledge_base_timezone)
    now = (after or utcnow()).astimezone(tz)
    hour, minute = (int(x) for x in kb.sync_time.split(":"))
    days = {int(d) for d in kb.sync_days.split(",") if d.strip()}
    for ahead in range(8):
        day = now.date() + timedelta(days=ahead)
        if day.weekday() in days:
            due = datetime.combine(day, time(hour, minute), tz)
            if due > now:
                return due.astimezone(UTC)
    return None


def start(kb_id: uuid.UUID, trigger: str, by_id: int | None, graph: Graph | None = None) -> None:
    with _lock:
        if kb_id in _running:
            raise Conflict("A sync is already running for this knowledge base.")
        _running.add(kb_id)

    def go() -> None:
        try:
            run(kb_id, trigger, by_id, graph)
        except Exception:  # never let a background thread die silently
            log.exception("Knowledge base %s: sync crashed", kb_id)
        finally:
            with _lock:
                _running.discard(kb_id)

    if get_settings().knowledge_base_sync_inline:
        go()
    else:
        threading.Thread(target=go, name=f"kb-sync-{kb_id}", daemon=True).start()


class _Sync:
    def __init__(self, db, kb: KnowledgeBase, run_row: KbSyncRun, graph: Graph):
        self.db, self.kb, self.run, self.graph = db, kb, run_row, graph
        # The selection is looked up on every sync, entries for missing items included: an item
        # matches its entry by SharePoint id, or else by the entry's path (deleted and uploaded
        # again gets a new id), so whatever was picked is synced whenever it's there.
        self.scopes = {s.item_id: s for s in db.scalars(select(KbScope).where(KbScope.kb_id == kb.id))}
        self.by_path = {(s.path, s.kind): s for s in self.scopes.values()}
        self.include_paths = [s.path for s in self.scopes.values() if s.mode == "INCLUDE"]
        self.items = {i.item_id: i for i in db.scalars(select(KbItem).where(KbItem.kb_id == kb.id))}
        self.seen: set[str] = set()
        self.unreadable: list[str] = []  # folder paths that couldn't be listed: nothing below is deleted
        self.folder_problems: list[str] = []  # folders that failed or were blocked (not in the report)
        self.limit = kb.max_file_mb * 1024 * 1024
        self.staging = StagingArea(kb.staging_path)  # the sync only ever writes here

    # ------------------------------------------------------------------ crawl

    def walk(self, folder_id: str, folder_path: str, inherited: str | None) -> None:
        for e in self.graph.children(self.kb.drive_id, folder_id):
            path = f"{folder_path}/{e.name}"
            kind = "FOLDER" if e.is_folder else "FILE"
            scope = self.scopes.get(e.item_id)
            if scope is None:
                scope = self.by_path.get((path, kind))  # same place, new id: still the one picked
            elif scope.path != path:
                scope.path = path  # moved or renamed in SharePoint: keep the selection readable
            mode = scope.mode if scope is not None else inherited
            included = mode == "INCLUDE"
            if e.is_folder:
                below = any(p.startswith(path + "/") for p in self.include_paths)
                if included:
                    self.folder(e, path)
                if included or below:
                    try:
                        self.walk(e.item_id, path, mode)
                    except GraphError as err:
                        self.unreadable.append(path)
                        if included:
                            self.record(e, path, "BLOCKED" if err.status in (401, 403) else "FAILED", err.message)
                            self.db.commit()
            elif included:
                self.file(e, path)
                self.db.commit()

    def folder(self, e: Entry, path: str) -> None:
        self.seen.add(e.item_id)
        prev = self.items.get(e.item_id)
        if prev is not None and prev.status not in ("DELETED",) and prev.path == path:
            status = "UNMODIFIED"
        else:
            status = "ADDED" if prev is None or prev.status == "DELETED" else "MODIFIED"
        self.record(e, path, status, None, has_copy=True)

    def file(self, e: Entry, path: str) -> None:
        self.seen.add(e.item_id)
        prev = self.items.get(e.item_id)
        had_copy = prev is not None and prev.has_local_copy
        if e.size is not None and e.size > self.limit:
            if had_copy:
                self.staging.delete(prev.path)
            self.record(e, path, "SKIPPED", f"Larger than the {self.kb.max_file_mb} MB limit.", has_copy=False)
            return
        unchanged = had_copy and prev.version_tag == e.version_tag and prev.path == path
        if unchanged and self.staging.exists(path):
            self.record(e, path, "UNMODIFIED", None, has_copy=True)
            return
        try:  # straight into staging (through a .part file, renamed when complete)
            size = self.graph.download(self.kb.drive_id, e.item_id, self.staging.path(path))
        except GraphError as err:
            status = "BLOCKED" if err.status in (401, 403) else "FAILED"
            self.record(e, path, status, err.message, has_copy=had_copy and status == "FAILED", keep_tag=True)
            return
        if had_copy and prev.path != path:
            self.staging.delete(prev.path)
        self.record(e, path, "MODIFIED" if had_copy else "ADDED", None, has_copy=True, size=size)

    # ------------------------------------------------------------------ bookkeeping

    def record(self, e: Entry, path: str, status: str, error: str | None, *, has_copy: bool | None = None,
               size: int | None = None, keep_tag: bool = False) -> None:
        item = self.items.get(e.item_id)
        if item is None:
            item = KbItem(kb_id=self.kb.id, item_id=e.item_id, kind="FOLDER" if e.is_folder else "FILE",
                          name=e.name, path=path, status=status, has_local_copy=False)
            self.db.add(item)
            self.items[e.item_id] = item
        if item.status != status or status in ("ADDED", "MODIFIED"):
            item.synced_at = utcnow()  # when it last changed: its status, or its content
        item.name, item.path, item.status, item.error = e.name, path, status, error
        item.last_run_id = self.run.id
        item.size = size if size is not None else e.size
        item.modified_at = e.modified_at
        if not keep_tag:  # a failed download must be retried next time, so keep the old tag
            item.version_tag = e.version_tag
        if has_copy is not None:
            item.has_local_copy = has_copy
        self.report(item, status, error)

    def report(self, item: KbItem, status: str, error: str | None) -> None:
        """A sync's report lists and counts files only. A folder that failed or was blocked isn't
        a sync item, but it still makes the sync partial and is named in the sync's error."""
        if item.kind == "FOLDER":
            if status in ("FAILED", "BLOCKED"):
                self.folder_problems.append(item.path)
            return
        if status != "UNMODIFIED":  # a sync stores only what changed; Unmodified is just counted
            self.db.merge(KbSyncItem(run_id=self.run.id, item_id=item.item_id, path=item.path,
                                     size=item.size, status=status, error=error))
        attr = status.lower()
        setattr(self.run, attr, getattr(self.run, attr) + 1)

    def remove_unseen(self) -> None:
        """kb_item mirrors SharePoint: whatever this sync didn't find is gone (or left the
        selection), so its local copy and its row are removed and the file is reported Deleted."""
        gone_folders: list[str] = []
        for item in list(self.items.values()):
            if item.item_id in self.seen:
                continue
            if any(item.path == p or item.path.startswith(p + "/") for p in self.unreadable):
                continue  # its folder couldn't be read this time: don't assume it's gone
            if item.kind == "FILE":
                if item.has_local_copy:
                    self.staging.delete(item.path)
                if item.status != "DELETED":  # rows kept as Deleted by older versions go quietly
                    self.report(item, "DELETED", None)
            else:
                gone_folders.append(item.path)
            self.db.delete(item)
            del self.items[item.item_id]
        self.db.commit()
        for path in sorted(gone_folders, key=lambda p: -len(p)):
            self.staging.prune(path)


def run(kb_id: uuid.UUID, trigger: str, by_id: int | None, graph: Graph | None = None) -> uuid.UUID:
    """Run one sync. Returns the run's id."""
    with new_session() as db:
        kb = db.get(KnowledgeBase, kb_id)
        node = db.get(HierarchyNode, kb.node_id) if kb is not None else None
        if kb is None or node is None or node.deleted_at is not None:
            raise Conflict("That knowledge base no longer exists.")
        run_row = KbSyncRun(kb_id=kb_id, trigger=trigger, started_by_id=by_id)
        db.add(run_row)
        kb.sync_status = KbStatus.SYNCING
        db.commit()

        try:
            sync = _Sync(db, kb, run_row, graph or source.client())
            root = sync.scopes.get(kb.root_item_id)  # "the whole library" is an entry on the root itself
            sync.walk(kb.root_item_id, "", root.mode if root is not None else None)
            sync.remove_unseen()
            problems = run_row.failed + run_row.blocked + len(sync.folder_problems)
            if sync.folder_problems:
                run_row.error = ("Couldn't read " + ", ".join(sorted(sync.folder_problems))
                                 + ". The files in it were left as they were." if len(sync.folder_problems) == 1 else
                                 "Couldn't read these folders: " + ", ".join(sorted(sync.folder_problems))
                                 + ". The files in them were left as they were.")
            run_row.status = "PARTIAL" if problems else "SUCCEEDED"
            kb.sync_status = KbStatus.PARTIAL if problems else KbStatus.READY
        except (GraphError, TokenUnavailable, StorageError) as err:
            db.rollback()
            run_row = db.get(KbSyncRun, run_row.id)
            kb = db.get(KnowledgeBase, kb_id)
            run_row.status, run_row.error = "FAILED", getattr(err, "message", None) or str(err)
            kb.sync_status = KbStatus.FAILED
        run_row.finished_at = utcnow()
        kb.last_sync_at = run_row.finished_at
        kb.next_sync_at = next_sync(kb)
        audit.record(db, "kb.synced", actor_id=by_id, system_code=node.system_code, node_id=node.id,
                     target_type="sync_run", target_id=str(run_row.id), node_name=node.name, trigger=trigger,
                     status=run_row.status, added=run_row.added, modified=run_row.modified,
                     deleted=run_row.deleted, failed=run_row.failed, skipped=run_row.skipped,
                     blocked=run_row.blocked, error=run_row.error)
        db.commit()
        status = run_row.status
    if status != "FAILED" and get_settings().knowledge_base_copy_mode == "after_sync":
        copy.copy_to_storage(kb_id, by_id)  # a failed copy is recorded there; it never fails the sync
    if status != "FAILED":
        hooks.run_after_sync(kb_id)  # e.g. the document checker queues new and changed files
    return run_row.id


def remove_staging(kb: KnowledgeBase) -> None:
    """Remove a deleted knowledge base's staging folder. Its storage copy is left to the downstream job."""
    StagingArea(kb.staging_path).delete_all()
