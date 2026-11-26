"""Users, user groups, and access: who may do what, on which node of which system.

    catalog.py        systems, their hierarchy levels, permissions and roles, defined in code
    models.py         the tables (users, user_group, group_member, source_system, hierarchy_level,
                      hierarchy_node, permission, role, role_permission, node_grant)
    seed.py           start-up: sync the catalogue into the database, create each system's root node
                      and the EVERYONE group; bootstrap administrators when nobody active is one
    access.py         the check (may X do P at node N?), the navigation modules, granting and
                      removing roles, the auto USER grant and the last-administrator rule
    authorization.py  @Can(P.X, at=Root(...) | Param("node_id")): endpoint guards, OR when stacked
    service.py        users (add, edit, deactivate, reactivate; never deleted) and groups (owners, members)
    hooks.py          the auth sign-in hook: refuse inactive users, create or refresh the user
    schemas.py        request and response bodies
    routers/          /api/me/access, /api/users, /api/groups, /api/systems, /api/roles,
                      /api/nodes/{id}/grants

Access is read from the database on every request; the token carries identity only.
Depends on auth (Identity, CurrentUser, revoke_sessions) and audit (record); neither imports users.
"""
