"""What other features may do after a knowledge base's sync, without this package knowing them.

    on_synced(fn)          register fn(kb_id), called after every sync that didn't fail
                           (app.main wires these up, e.g. the document checker queues the files)
    run_after_sync(kb_id)  called by sync.run; a hook that raises is logged and never fails the sync
"""

import logging
import uuid
from collections.abc import Callable

log = logging.getLogger("datahub")
SyncHook = Callable[[uuid.UUID], None]
_after_sync: list[SyncHook] = []


def on_synced(hook: SyncHook) -> SyncHook:
    if hook not in _after_sync:
        _after_sync.append(hook)
    return hook


def run_after_sync(kb_id: uuid.UUID) -> None:
    for hook in list(_after_sync):
        try:
            hook(kb_id)
        except Exception:
            log.exception("Knowledge base %s: after-sync hook %s failed", kb_id, getattr(hook, "__name__", hook))
