"""Copy to storage: make a knowledge base's storage base match its staging folder (new and changed
files copied, gone ones removed). A downstream step, separate from the sync:

    PORTAL_KNOWLEDGE_BASE_COPY_MODE=manual       (default) Enterprise Data & Knowledge Portal never copies by itself; an
                                                  external job or an operator runs it, e.g.
                                                  `python -m app.knowledge_bases.copy <id>` from backend/
    PORTAL_KNOWLEDGE_BASE_COPY_MODE=after_sync   Enterprise Data & Knowledge Portal runs it after each successful sync

Every storage target is a placeholder for now (storage.py), so a copy ends with "not available
yet". A failed copy is logged and written to the audit log ("kb.copy_failed"); it never fails the
sync that came before it.
"""

import logging
import sys
import uuid

from app.audit import service as audit
from app.db.session import new_session
from app.knowledge_bases.models import KnowledgeBase
from app.knowledge_bases.storage import StagingArea, StorageError, target_for
from app.users.models import HierarchyNode

log = logging.getLogger("datahub")


def copy_to_storage(kb_id: uuid.UUID, by_id: int | None = None) -> str | None:
    """Copy one knowledge base's staging folder to its storage base. Returns None when it worked,
    else the reason it didn't (also written to the audit log)."""
    with new_session() as db:
        kb = db.get(KnowledgeBase, kb_id)
        node = db.get(HierarchyNode, kb.node_id) if kb is not None else None
        if kb is None or node is None or node.deleted_at is not None:
            return "That knowledge base no longer exists."
        error = None
        try:
            target_for(kb.storage_base).mirror_from(StagingArea(kb.staging_path))
        except StorageError as e:
            error = str(e)
            log.warning("Knowledge base %s: copy to storage failed: %s", kb_id, error)
        audit.record(db, "kb.copy_failed" if error else "kb.copied", actor_id=by_id, system_code=node.system_code,
                     node_id=node.id, target_type="knowledge_base", target_id=str(kb.id), node_name=node.name,
                     staging_path=kb.staging_path, storage_base=kb.storage_base, error=error)
        db.commit()
        return error


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("Usage: python -m app.knowledge_bases.copy <knowledge base id>", file=sys.stderr)
        return 2
    try:
        kb_id = uuid.UUID(argv[0])
    except ValueError:
        print(f"Not a knowledge base id: {argv[0]}", file=sys.stderr)
        return 2
    error = copy_to_storage(kb_id)
    if error:
        print(error, file=sys.stderr)
        return 1
    print(f"Copied knowledge base {kb_id} to storage.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
