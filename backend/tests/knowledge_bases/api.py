"""Creating a knowledge base through the API: multipart, with its required approval evidence."""

import json

from app.db.base import uuid7

APPROVAL = ("Approval.pdf", b"%PDF-1.4 approved by the risk committee", "application/pdf")


def post_kb(client, headers, body: dict, approvals=(APPROVAL,)):
    """POST /api/knowledge-bases with `body` as the settings and `approvals` as (name, bytes, type) files.
    Without an "id" in `body`, a new one (as GET /new-id would give) is put in."""
    if "id" not in body:
        body = {**body, "id": str(uuid7())}
    return client.post("/api/knowledge-bases", headers=headers, data={"data": json.dumps(body)},
                       files=[("approvals", a) for a in approvals])
