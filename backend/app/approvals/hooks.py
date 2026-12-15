"""What a feature registers to have things approved (wired in app.main).

    register(ApprovalKind(...))   e.g. Spaces registers SPACE_DOCUMENT

Approvals never imports a feature: the feature calls service.submit / cancel_subject, and hears
about decisions through its kind's `on_decided`.
"""

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.approvals.models import ApprovalRequest, Decision
from app.core.errors import InvalidRequest
from app.users.models import User

# (db, request, decision, decided_by, comment): the feature updates its subject. Runs inside the
# decision's transaction, so an error undoes the decision too.
OnDecided = Callable[[Session, ApprovalRequest, Decision, User, str | None], None]


@dataclass(frozen=True)
class ApprovalKind:
    code: str  # e.g. "SPACE_DOCUMENT"
    label: str  # e.g. "Document"
    system_code: str  # the source system (audit, and where the subject lives)
    # What a decider holds at the request's node (e.g. spaces.document.approve): holding it anywhere shows
    # the Approvals page. None: it's shown only while something waits for them.
    permission: str | None
    on_decided: OnDecided
    # May whoever made or submitted it decide it too? (Not for documents; allowed for the Marketplace's
    # requests for now.)
    self_approval: bool = False


_kinds: dict[str, ApprovalKind] = {}


def register(kind: ApprovalKind) -> None:
    _kinds[kind.code] = kind


def kinds() -> list[ApprovalKind]:
    return list(_kinds.values())


def kind(code: str) -> ApprovalKind:
    k = _kinds.get(code)
    if k is None:
        raise InvalidRequest(f"Nothing of kind {code!r} can be approved.")
    return k
