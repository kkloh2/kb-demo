"""What other features may do after documents' files change in a space, without this package knowing them.

    on_files_changed(fn)       register fn(document_ids), called after an upload, a restore or a discard
                               has been committed (app.main wires these up, e.g. the document checker
                               queues the versions whose file it hasn't checked)
    run_files_changed(ids)     called by documents.py; a hook that raises is logged and never fails the change
"""

import logging
import uuid
from collections.abc import Callable

log = logging.getLogger("datahub")
FilesHook = Callable[[list[uuid.UUID]], object]
_after_change: list[FilesHook] = []


def on_files_changed(hook: FilesHook) -> FilesHook:
    if hook not in _after_change:
        _after_change.append(hook)
    return hook


def run_files_changed(document_ids: list[uuid.UUID]) -> None:
    for hook in list(_after_change):
        try:
            hook(document_ids)
        except Exception:
            log.exception("Spaces: files-changed hook %s failed", getattr(hook, "__name__", hook))
