"""User endpoints (administrators: users.manage at the Administration root).

    GET    /api/users                       every active user (?include_inactive=true for all), by LAN ID
    GET    /api/users/{lan_id}              one user
    PUT    /api/users/{lan_id}              add a user before their first sign-in, or edit their details
    POST   /api/users/{lan_id}/deactivate   stop them signing in; their sessions end, their access is kept
    POST   /api/users/{lan_id}/reactivate   let them sign in again, with the access they had
    GET    /api/users/{lan_id}/access       their modules, groups, and every grant that counts for them

Users are never deleted.
"""

from fastapi import APIRouter, Response, status

from app.auth.dependencies import CurrentUser
from app.db.base import utcnow
from app.db.session import Db
from app.users import access, service
from app.users.authorization import Can
from app.users.catalog import P
from app.users.routers.common import ADMINISTRATION, FORBIDDEN_403, LanId, grant_fields, user_out
from app.users.schemas import UserAccessOut, UserGrantOut, UserOut, UserUpsert

router = APIRouter(prefix="/users", tags=["users"])
NOT_FOUND = {404: {"description": "No such user"}}


@router.get("", response_model=list[UserOut], responses=FORBIDDEN_403)
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def list_users(db: Db, include_inactive: bool = False) -> list[UserOut]:
    return [user_out(u) for u in service.list_users(db, include_inactive=include_inactive)]


@router.get("/{lan_id}", response_model=UserOut, responses={**FORBIDDEN_403, **NOT_FOUND})
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def get_user(lan_id: LanId, db: Db) -> UserOut:
    return user_out(service.require_user(db, lan_id))


@router.put(
    "/{lan_id}",
    response_model=UserOut,
    responses={201: {"model": UserOut, "description": "User added"}, **FORBIDDEN_403,
               409: {"description": "Email used by another user"}},
)
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def upsert_user(lan_id: LanId, body: UserUpsert, db: Db, p: CurrentUser, response: Response) -> UserOut:
    """Add the user (201) or update their details (200). The directory refreshes them at sign-in."""
    result = service.upsert_user(db, service.actor(db, p.lan_id), lan_id, display_name=body.display_name,
                                 email=body.email, department=body.department, title=body.title)
    if result.created:
        response.status_code = status.HTTP_201_CREATED
    return user_out(result.user)


@router.post(
    "/{lan_id}/deactivate",
    response_model=UserOut,
    responses={**FORBIDDEN_403, **NOT_FOUND, 409: {"description": "Yourself, or the last active administrator"}},
)
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def deactivate_user(lan_id: LanId, db: Db, p: CurrentUser) -> UserOut:
    return user_out(service.deactivate_user(db, service.actor(db, p.lan_id), lan_id))


@router.post("/{lan_id}/reactivate", response_model=UserOut, responses={**FORBIDDEN_403, **NOT_FOUND})
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def reactivate_user(lan_id: LanId, db: Db, p: CurrentUser) -> UserOut:
    return user_out(service.reactivate_user(db, service.actor(db, p.lan_id), lan_id))


@router.get("/{lan_id}/access", response_model=UserAccessOut, responses={**FORBIDDEN_403, **NOT_FOUND})
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def user_access(lan_id: LanId, db: Db) -> UserAccessOut:
    """Where each piece of the user's access comes from: direct grants, their groups, and EVERYONE."""
    user = service.require_user(db, lan_id)
    now = utcnow()
    grants = [
        UserGrantOut(**grant_fields(db, v.grant, v.node), via=v.via, via_name=v.via_name,
                     active=user.active and v.node.deleted_at is None
                     and (v.grant.expires_at is None or v.grant.expires_at > now))
        for v in service.access_of(db, user)
    ]
    return UserAccessOut(
        user=user_out(user),
        modules=[m.code for m in access.modules_of(db, user)],
        groups=[{"code": g.code, "name": g.name, "is_owner": owner} for g, owner in service.groups_of(db, user)],
        grants=grants,
    )
