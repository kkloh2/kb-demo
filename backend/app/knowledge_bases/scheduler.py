"""Starts the DAILY syncs that are due. One background thread, checking every minute.
Started and stopped with the app (app.main), when settings.knowledge_base_scheduler is on."""

import logging
import threading
import uuid

from sqlalchemy import select

from app.core.errors import Conflict
from app.db.base import utcnow
from app.db.session import new_session
from app.knowledge_bases import sync
from app.knowledge_bases.models import KnowledgeBase, Schedule
from app.users.models import HierarchyNode

log = logging.getLogger("datahub")
_stop = threading.Event()
_thread: threading.Thread | None = None


def due_now() -> list[uuid.UUID]:
    with new_session() as db:
        return list(db.scalars(
            select(KnowledgeBase.id)
            .join(HierarchyNode, HierarchyNode.id == KnowledgeBase.node_id)
            .where(HierarchyNode.deleted_at.is_(None), KnowledgeBase.sync_schedule != Schedule.MANUAL,
                   KnowledgeBase.next_sync_at.is_not(None), KnowledgeBase.next_sync_at <= utcnow())
        ))


def tick() -> list[uuid.UUID]:
    """Start every due sync that isn't already running. Returns the ones started."""
    started = []
    for kb_id in due_now():
        try:
            sync.start(kb_id, "SCHEDULE", None)
            started.append(kb_id)
        except Conflict:
            pass  # still running from last time
    return started


def _loop(interval: float) -> None:
    while not _stop.wait(interval):
        try:
            tick()
        except Exception:
            log.exception("Knowledge base scheduler: tick failed")


def start(interval: float = 60) -> None:
    global _thread
    if _thread is not None and _thread.is_alive():
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, args=(interval,), name="kb-scheduler", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
