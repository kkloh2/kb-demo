"""The users module's auth sign-in hook, registered in app.main.

    record_sign_in   refuse inactive users; create or refresh the user from the directory details

It runs inside auth's sign-in transaction (auth commits), after the directory has accepted the
password. It adds no token claims: access is read from the database on every request.
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.errors import Unauthenticated
from app.auth.identity import Identity
from app.audit import service as audit
from app.db.base import utcnow
from app.users import service
from app.users.models import User

INACTIVE = "Your Enterprise Data & Knowledge Portal account is inactive. Ask an administrator to reactivate it."


def record_sign_in(db: Session, identity: Identity) -> None:
    user = service.get_by_lan_id(db, identity.lan_id)
    if user is not None and not user.active:
        raise Unauthenticated(INACTIVE)
    created = user is None
    if user is None:
        user = User(lan_id=identity.lan_id)
        db.add(user)
    user.display_name = identity.display_name or identity.lan_id
    email = (identity.email or "").strip().lower() or None
    if email is not None and db.scalar(select(User.id).where(User.email == email, User.lan_id != identity.lan_id)):
        email = None  # someone else has it; don't let a directory quirk block the sign-in
    user.email = email
    user.department = identity.department
    user.title = identity.title
    user.last_login_at = utcnow()
    db.flush()
    if created:
        audit.record(db, "user.created", target_type="user", target_id=user.lan_id, user=user.lan_id,
                     reason="first_sign_in")
    audit.record(db, "user.signed_in", actor_id=user.id, target_type="user", target_id=user.lan_id)
