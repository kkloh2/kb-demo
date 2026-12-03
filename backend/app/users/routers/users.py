"""User endpoints (administrators: users.manage at the Administration root).

    GET    /api/users                       a page of users (?q= LAN ID or name, ?sort=, ?include_inactive=true)
    GET    /api/users/{lan_id}              one user
    POST   /api/users/{lan_id}/deactivate   stop them signing in; their sessions end, their access is kept
    POST   /api/users/{lan_id}/reactivate   let them sign in again, with the access they had
    GET    /api/users/{lan_id}/access       their modules, groups, and every grant that counts for them

Users are created when they first sign in (from their directory entry, refreshed at every
sign-in); administrators don't add them. Users are never deleted.
"""

from fastapi import APIRouter

from sqlalchemy import select

from app.auth.dependencies import CurrentUser
from app.core.paging import Col, Page, Paging, page_of, page_query, search_any
from app.db.base import utcnow
from app.db.session import Db
from app.users import access, service
from app.users.authorization import Can
from app.users.catalog import P
from app.users.routers.common import ADMINISTRATION, FORBIDDEN_403, LanId, grant_fields, user_out
from app.users.models import User, UserStatus
from app.users.schemas import UserAccessOut, UserGrantOut, UserOut

router = APIRouter(prefix="/users", tags=["users"])
NOT_FOUND = {404: {"description": "No such user"}}


USER_SORT = {"lan_id": Col(User.lan_id), "name": Col(User.display_name), "department": Col(User.department),
             "title": Col(User.title), "email": Col(User.email), "status": Col(User.status),
             "last_login": Col(User.last_login_at, desc=True)}


@router.get("", response_model=Page[UserOut], responses=FORBIDDEN_403)
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def list_users(db: Db, p: Paging, include_inactive: bool = False) -> Page[UserOut]:
    query = select(User)
    if not include_inactive:
        query = query.where(User.status == UserStatus.ACTIVE)
    if p.search:
        query = query.where(search_any(p, User.lan_id, User.display_name))
    rows, total = page_query(db, query, p, USER_SORT, "lan_id", User.id)
    return Page[UserOut](**page_of([user_out(u) for u in rows], total, p))


@router.get("/{lan_id}", response_model=UserOut, responses={**FORBIDDEN_403, **NOT_FOUND})
@Can(P.USERS_MANAGE, at=ADMINISTRATION)
def get_user(lan_id: LanId, db: Db) -> UserOut:
    return user_out(service.require_user(db, lan_id))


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
