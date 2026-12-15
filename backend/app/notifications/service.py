"""notify(db, user, subject, message): tell someone something. A placeholder: it only logs, until the
notification module (e.g. email) is built. Never raises, so it can't undo what the caller did."""

import logging

from sqlalchemy.orm import Session

from app.users.models import User

log = logging.getLogger("datahub.notifications")


def notify(db: Session, user: User | None, subject: str, message: str) -> None:
    if user is None:
        return
    log.info("Notification (not sent: no notification module yet) to %s: %s. %s", user.lan_id, subject, message)
