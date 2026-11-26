"""User group endpoints.

    GET    /api/groups                          signed in    administrators: every group; others: their groups
    GET    /api/groups/{code}                   members, administrators   the group and its members
    POST   /api/groups                          administrators            create a group with its owners
    PATCH  /api/groups/{code}                   owners, administrators    rename it / change its description
    DELETE /api/groups/{code}                   administrators            delete it, its members and its grants
    PUT    /api/groups/{code}/members/{lan_id}  owners, administrators    add a member, or set is_owner
    DELETE /api/groups/{code}/members/{lan_id}  owners, administrators    remove a member

EVERYONE (every active user) is listed but can't be changed.
"""

from fastapi import APIRouter, Response, status

from app.auth.dependencies import CurrentUser
from app.core.errors import NotFound
from app.db.session import Db
from app.users import service
from app.users.authorization import Can
from app.users.catalog import P
from app.users.models import GroupKind, UserGroup
from app.users.routers.common import ADMINISTRATION, FORBIDDEN_403, GroupCode, LanId
from app.users.schemas import GroupDetailOut, GroupIn, GroupOut, GroupPatch, MemberIn, MemberOut

router = APIRouter(prefix="/groups", tags=["groups"])
NOT_FOUND = {404: {"description": "No such group (or user)"}}


def _out(db, group: UserGroup, me, counts: dict[int, int] | None = None) -> GroupOut:
    counts = counts if counts is not None else service.member_counts(db)
    return GroupOut(
        code=group.code, name=group.name, kind=group.kind, description=group.description,
        member_count=None if group.kind == GroupKind.EVERYONE else counts.get(group.id, 0),
        can_manage=service.can_manage_group(db, me, group),
    )


def _detail(db, group: UserGroup, me) -> GroupDetailOut:
    members = [
        MemberOut(lan_id=u.lan_id, display_name=u.display_name, status=u.status, is_owner=m.is_owner, added_at=m.added_at)
        for u, m in service.members_of(db, group)
    ]
    return GroupDetailOut(**_out(db, group, me).model_dump(), members=members)


@router.get("", response_model=list[GroupOut])
def list_groups(db: Db, p: CurrentUser) -> list[GroupOut]:
    me = service.actor(db, p.lan_id)
    counts = service.member_counts(db)
    return [_out(db, g, me, counts) for g in service.list_groups(db, me)]


@router.get("/{code}", response_model=GroupDetailOut, responses=NOT_FOUND)
def get_group(code: GroupCode, db: Db, p: CurrentUser) -> GroupDetailOut:
    me = service.actor(db, p.lan_id)
    group = service.require_group(db, code)
    if not service.can_see_group(db, me, group):
        raise NotFound(f"No group {code.strip().upper()!r}.")  # don't reveal groups you're not in
    return _detail(db, group, me)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=GroupDetailOut,
             responses={**FORBIDDEN_403, 409: {"description": "Code taken, or an inactive owner"}})
@Can(P.GROUPS_MANAGE, at=ADMINISTRATION)
def create_group(body: GroupIn, db: Db, p: CurrentUser, response: Response) -> GroupDetailOut:
    me = service.actor(db, p.lan_id)
    group = service.create_group(db, me, name=body.name, code=body.code, description=body.description, owners=body.owners)
    response.headers["Location"] = f"/api/groups/{group.code}"
    return _detail(db, group, me)


@router.patch("/{code}", response_model=GroupDetailOut, responses={**FORBIDDEN_403, **NOT_FOUND})
def update_group(code: GroupCode, body: GroupPatch, db: Db, p: CurrentUser) -> GroupDetailOut:
    me = service.actor(db, p.lan_id)
    group = service.update_group(db, me, service.require_group(db, code), name=body.name, description=body.description)
    return _detail(db, group, me)


@router.delete("/{code}", status_code=status.HTTP_204_NO_CONTENT,
               responses={**FORBIDDEN_403, **NOT_FOUND, 409: {"description": "EVERYONE, or the last administrators"}})
@Can(P.GROUPS_MANAGE, at=ADMINISTRATION)
def delete_group(code: GroupCode, db: Db, p: CurrentUser) -> Response:
    service.delete_group(db, service.actor(db, p.lan_id), service.require_group(db, code))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/{code}/members/{lan_id}", response_model=GroupDetailOut,
            responses={**FORBIDDEN_403, **NOT_FOUND, 409: {"description": "Inactive user, or no owner left"}})
def set_member(code: GroupCode, lan_id: LanId, body: MemberIn, db: Db, p: CurrentUser) -> GroupDetailOut:
    me = service.actor(db, p.lan_id)
    group = service.require_group(db, code)
    service.set_member(db, me, group, lan_id, is_owner=body.is_owner)
    return _detail(db, group, me)


@router.delete("/{code}/members/{lan_id}", status_code=status.HTTP_204_NO_CONTENT,
               responses={**FORBIDDEN_403, **NOT_FOUND, 409: {"description": "Last owner, or the last administrators"}})
def remove_member(code: GroupCode, lan_id: LanId, db: Db, p: CurrentUser) -> Response:
    service.remove_member(db, service.actor(db, p.lan_id), service.require_group(db, code), lan_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
