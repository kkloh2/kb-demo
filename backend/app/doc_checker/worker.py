"""The background worker: a few threads (PORTAL_DOC_CHECKER_WORKERS) that take waiting checks
one at a time and run them. Woken at once when a check is queued; otherwise they look again every
10 seconds. Started and stopped with the app (app.main) when PORTAL_DOC_CHECKER_WORKER is on."""

import logging
import threading

from app.doc_checker import service

log = logging.getLogger("datahub")
_wake = threading.Event()
_stop = threading.Event()
_threads: list[threading.Thread] = []


def notify() -> None:
    """A check was queued: wake the workers."""
    _wake.set()


def _loop() -> None:
    while not _stop.is_set():
        try:
            check_id = service.claim()
            if check_id is not None:
                service.process(check_id)
                continue
        except Exception:
            log.exception("Document checker: worker failed")
        _wake.wait(10)
        _wake.clear()


def start(workers: int = 1) -> None:
    if any(t.is_alive() for t in _threads):
        return
    service.recover()
    try:
        service.queue_space()  # space files uploaded while checks weren't running (or before they existed)
    except Exception:
        log.exception("Document checker: couldn't queue space documents")
    _stop.clear()
    _threads.clear()
    for n in range(max(1, workers)):
        t = threading.Thread(target=_loop, name=f"doc-checker-{n + 1}", daemon=True)
        t.start()
        _threads.append(t)


def stop() -> None:
    _stop.set()
    _wake.set()
