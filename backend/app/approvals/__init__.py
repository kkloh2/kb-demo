"""Approvals: one inbox for decisions on what features submit (see service.py and models.py).

A feature registers an ApprovalKind (hooks.py) in app.main, calls service.submit, and hears about
decisions through the kind's on_decided. Decisions are made only on the Approvals page.
"""
