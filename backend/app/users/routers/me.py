"""The signed-in caller's own access, for the UI. The server checks every request again.

    GET /api/me/access   the navigation panel (modules) and every node where the caller holds a role
"""

from fastapi import APIRouter

from app.auth.dependencies import CurrentUser
from app.db.session import Db
from app.users import access, service
from app.users.schemas import ModuleOut, MyAccessOut, NodeAccessOut

router = APIRouter(prefix="/me", tags=["me"])


@router.get("/access", response_model=MyAccessOut)
def my_access(db: Db, p: CurrentUser) -> MyAccessOut:
    me = service.actor(db, p.lan_id)
    return MyAccessOut(
        lan_id=me.lan_id,
        modules=[ModuleOut(code=m.code, name=m.name, icon=m.icon, node_id=m.node_id) for m in access.modules_of(db, me)],
        nodes=[
            NodeAccessOut(node_id=a.node.id, system=a.node.system_code, node_type=a.node.node_type, name=a.node.name,
                          roles=sorted(a.roles), permissions=sorted(a.permissions))
            for a in access.nodes_of(db, me)
        ],
    )
