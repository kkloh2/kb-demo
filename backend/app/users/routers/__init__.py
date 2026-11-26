"""The users module's HTTP endpoints, one router per resource, combined into `router` for app.main.

    me.py        /api/me/access (the caller's navigation panel and nodes)
    users.py     /api/users
    groups.py    /api/groups
    systems.py   /api/systems, /api/roles, /api/nodes/{id}/grants
    common.py    shared path parameters and response helpers
"""

from fastapi import APIRouter

from app.users.routers import groups, me, systems, users

router = APIRouter()
router.include_router(me.router)
router.include_router(users.router)
router.include_router(groups.router)
router.include_router(systems.router)

__all__ = ["router"]
