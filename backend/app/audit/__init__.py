"""Audit: the append-only record of every change and sign-in, shared by every feature.

    models.py    audit_event, and the SQLite triggers that refuse UPDATE and DELETE on it
    service.py   record(...) to add an event to the caller's transaction; list_events(...) to read
    schemas.py   response bodies
    router.py    GET /api/audit

Layering: models.py and service.py import no other feature (their foreign keys name the users
and hierarchy_node tables as text, and callers pass ids), so every feature can write events.
router.py sits on top and may use the users module's access check (@Can) and user records;
only app.main imports it.
"""
