"""Endpoint authorization: @Can(permission, at=where).

    @router.get("/users")
    @Can(P.USERS_MANAGE, at=Root(SystemCode.ADMINISTRATION))     # at the system's root node
    def list_users(db: Db): ...

    @router.post("/nodes/{node_id}/grants")
    @Can(P.SYSTEMS_MANAGE, at=Root(SystemCode.ADMINISTRATION))
    @Can(P.SOMETHING, at=Param("node_id"))                        # OR: at the node in the path
    def add_grant(node_id: int, ...): ...

The caller must hold, on that node, a role carrying the permission (see access.py). It is read
from the database on every request, so granting or removing a role applies at once.

Stacked @Can decorators combine with OR. Put them directly above the function and below the
@router decorator: FastAPI reads the signature when @router registers it. They require sign-in
(no token -> 401), answer 404 when the node in the path doesn't exist, and 403 when the
permission isn't held. The endpoint may still take `p: CurrentUser` and `db: Db` itself.
"""

import functools
import inspect
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, TypeVar

from sqlalchemy.orm import Session

from app.auth.dependencies import CurrentUser
from app.auth.identity import Principal
from app.core.errors import Forbidden
from app.db.session import Db
from app.users import access
from app.users.models import User

F = TypeVar("F", bound=Callable[..., Any])

_PRINCIPAL = "_authz_principal"
_DB = "_authz_db"
FORBIDDEN = "You don't have permission to do this."


@dataclass(frozen=True)
class Root:
    """The root node of a system."""

    system_code: str

    def node_id(self, db: Session, arguments: Mapping[str, Any]) -> int:
        return access.root_node(db, self.system_code).id


@dataclass(frozen=True)
class Param:
    """The node named by the endpoint parameter with this name: its node id, or, with `to_node`,
    something else that leads to a node (e.g. a knowledge base's UUID -> its node).
    to_node raises NotFound (-> 404) when there's no such thing."""

    name: str
    to_node: Callable[[Session, Any], int] | None = None

    def node_id(self, db: Session, arguments: Mapping[str, Any]) -> int:
        if self.to_node is not None:
            return self.to_node(db, arguments[self.name])
        return access.require_node(db, int(arguments[self.name])).id  # NotFound -> 404


class Can:
    def __init__(self, permission: str, *, at: Root | Param):
        self.permission = str(permission)
        self.at = at

    def __repr__(self) -> str:
        return f"Can({self.permission}, at={self.at})"

    def allows(self, db: Session, user: User | None, arguments: Mapping[str, Any]) -> bool:
        node_id = self.at.node_id(db, arguments)
        return user is not None and access.can(db, user, self.permission, node_id)

    def __call__(self, endpoint: F) -> F:
        inner: list[Can] = list(getattr(endpoint, "access_guards", []))
        original = getattr(endpoint, "guarded_endpoint", endpoint)
        signature = inspect.signature(original)
        for name in (_PRINCIPAL, _DB):
            if name in signature.parameters:
                raise TypeError(f"{original.__qualname__} already has a {name} parameter.")
        if isinstance(self.at, Param) and self.at.name not in signature.parameters:
            raise TypeError(f"{original.__qualname__} has no {self.at.name!r} parameter for Can to read the node from.")
        guards = [*inner, self]

        def check(kwargs: dict[str, Any]) -> None:
            principal: Principal = kwargs.pop(_PRINCIPAL)
            db: Session = kwargs.pop(_DB)
            from app.users.service import get_by_lan_id  # avoid an import cycle at module load

            user = get_by_lan_id(db, principal.lan_id)
            if not any(g.allows(db, user, kwargs) for g in guards):
                raise Forbidden(FORBIDDEN)

        if inspect.iscoroutinefunction(original):

            @functools.wraps(original)
            async def wrapper(*args: Any, **kwargs: Any) -> Any:
                check(kwargs)
                return await original(*args, **kwargs)

        else:

            @functools.wraps(original)
            def wrapper(*args: Any, **kwargs: Any) -> Any:
                check(kwargs)
                return original(*args, **kwargs)

        extra = [
            inspect.Parameter(_PRINCIPAL, inspect.Parameter.KEYWORD_ONLY, annotation=CurrentUser),
            inspect.Parameter(_DB, inspect.Parameter.KEYWORD_ONLY, annotation=Db),
        ]
        wrapper.__signature__ = signature.replace(parameters=[*signature.parameters.values(), *extra])  # type: ignore[attr-defined]
        wrapper.access_guards = tuple(guards)  # type: ignore[attr-defined]
        wrapper.guarded_endpoint = original  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]
