"""Systems, the role catalogue, and who holds what on each node.

    GET    /api/systems                        administration.use   every system, with its root node and levels
    GET    /api/roles                          administration.use   every role with its permissions (read-only)
    GET    /api/nodes/{node_id}/grants         systems.manage       who holds what on the node
    POST   /api/nodes/{node_id}/grants         systems.manage       grant a role {lan_id | group, role}
    DELETE /api/nodes/{node_id}/grants/{id}    systems.manage       remove a grant

Granting a node below a system's root also grants USER at that root when it's missing (AUTO).
Systems, levels, roles and permissions are defined in code (catalog.py) and can't be edited here.
"""

from fastapi import APIRouter, Response, status
from sqlalchemy import select

from app.auth.dependencies import CurrentUser
from app.core.errors import NotFound
from app.db.session import Db
from app.users import access, catalog, service
from app.users.authorization import Can
from app.users.catalog import P
from app.users.models import HierarchyLevel, HierarchyNode, NodeGrant, Permission, Role, RolePermission, SourceSystem
from app.users.routers.common import ADMINISTRATION, FORBIDDEN_403, grant_out
from app.users.schemas import CatalogOut, GrantIn, GrantOut, PermissionOut, RoleOut, SystemOut

router = APIRouter(tags=["systems"])
NODE_404 = {404: {"description": "No such node (or grant, user, group)"}}


@router.get("/systems", response_model=list[SystemOut], responses=FORBIDDEN_403)
@Can(P.ADMINISTRATION_USE, at=ADMINISTRATION)
def list_systems(db: Db) -> list[SystemOut]:
    roots = {n.system_code: n.id for n in db.scalars(select(HierarchyNode).where(HierarchyNode.node_type == catalog.ROOT))}
    levels: dict[str, dict[str, str | None]] = {}
    for lv in db.scalars(select(HierarchyLevel)):
        levels.setdefault(lv.system_code, {})[lv.node_type] = lv.parent_type
    systems = db.scalars(select(SourceSystem).order_by(SourceSystem.nav_order, SourceSystem.code))
    return [
        SystemOut(code=s.code, name=s.name, icon=s.icon, nav_order=s.nav_order, in_nav=s.in_nav,
                  root_node_id=roots[s.code], levels=levels.get(s.code, {}))
        for s in systems
    ]


@router.get("/roles", response_model=CatalogOut, responses=FORBIDDEN_403)
@Can(P.ADMINISTRATION_USE, at=ADMINISTRATION)
def list_roles(db: Db) -> CatalogOut:
    perms: dict[tuple[str, str, str], list[str]] = {}
    for rp in db.scalars(select(RolePermission)):
        perms.setdefault((rp.system_code, rp.node_type, rp.role_code), []).append(rp.permission_code)
    roles = db.scalars(select(Role).order_by(Role.system_code, Role.node_type, Role.code))
    return CatalogOut(
        roles=[RoleOut(system=r.system_code, node_type=r.node_type, code=r.code, name=r.name, description=r.description,
                       permissions=sorted(perms.get((r.system_code, r.node_type, r.code), []))) for r in roles],
        permissions=[PermissionOut(system=p.system_code, code=p.code, name=p.name)
                     for p in db.scalars(select(Permission).order_by(Permission.system_code, Permission.code))],
    )


@router.get("/nodes/{node_id}/grants", response_model=list[GrantOut], responses={**FORBIDDEN_403, **NODE_404})
@Can(P.SYSTEMS_MANAGE, at=ADMINISTRATION)
def list_grants(node_id: int, db: Db) -> list[GrantOut]:
    return [grant_out(db, g) for g in access.grants_on(db, access.require_node(db, node_id))]


@router.post("/nodes/{node_id}/grants", status_code=status.HTTP_201_CREATED, response_model=GrantOut,
             responses={**FORBIDDEN_403, **NODE_404, 409: {"description": "Already held, or an inactive user"},
                        422: {"description": "Not a role at this level"}})
@Can(P.SYSTEMS_MANAGE, at=ADMINISTRATION)
def add_grant(node_id: int, body: GrantIn, db: Db, p: CurrentUser) -> GrantOut:
    me = service.actor(db, p.lan_id)
    node = access.require_node(db, node_id)
    who = (access.Principal(user=service.require_user(db, body.lan_id)) if body.lan_id
           else access.Principal(group=service.require_group(db, body.group or "")))
    g = access.grant(db, me, node, who, body.role)
    db.commit()
    return grant_out(db, g)


@router.delete("/nodes/{node_id}/grants/{grant_id}", status_code=status.HTTP_204_NO_CONTENT,
               responses={**FORBIDDEN_403, **NODE_404, 409: {"description": "Would leave no active administrator"}})
@Can(P.SYSTEMS_MANAGE, at=ADMINISTRATION)
def remove_grant(node_id: int, grant_id: int, db: Db, p: CurrentUser) -> Response:
    g = db.get(NodeGrant, grant_id)
    if g is None or g.node_id != node_id:
        raise NotFound(f"No grant {grant_id} on node {node_id}.")
    access.revoke(db, service.actor(db, p.lan_id), g)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
