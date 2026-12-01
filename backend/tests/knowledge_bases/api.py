"""Creating a knowledge base through the API: multipart, with its required approval evidence."""

import json

APPROVAL = ("Approval.pdf", b"%PDF-1.4 approved by the risk committee", "application/pdf")


def post_kb(client, headers, body: dict, approvals=(APPROVAL,)):
    """POST /api/knowledge-bases with `body` as the settings and `approvals` as (name, bytes, type) files."""
    return client.post("/api/knowledge-bases", headers=headers, data={"data": json.dumps(body)},
                       files=[("approvals", a) for a in approvals])
