"""A data product's approval evidence: the files that show its creation was approved. Checked and
read like a knowledge base's (same types, size and count: knowledge_bases.approvals.read_uploads);
kept in the database (dp_approval_file), never copied anywhere.

    add(db, by, dp_id, node, uploads)   store them (service.create requires at least one)
    listed(db, dp_id) / get()           the files (without their content) / one file with its content
"""

import hashlib
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.audit import service as audit
from app.core.errors import InvalidRequest, NotFound
from app.data_products.models import DpApprovalFile
from app.knowledge_bases.approvals import MAX_FILES, Upload, read_uploads  # noqa: F401  (shared rules)
from app.users.models import HierarchyNode, User


def add(db: Session, by: User, dp_id: uuid.UUID, node: HierarchyNode, uploads: list[Upload]) -> list[DpApprovalFile]:
    """Store the files and record it. The caller commits."""
    if not uploads:
        raise InvalidRequest("Upload the approval evidence: at least one file.")
    rows = [DpApprovalFile(dp_id=dp_id, file_name=u.file_name, content_type=u.content_type, size=len(u.content),
                           sha256=hashlib.sha256(u.content).hexdigest(), content=u.content, uploaded_by_id=by.id)
            for u in uploads]
    db.add_all(rows)
    db.flush()
    audit.record(db, "dp.approval_added", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="data_product", target_id=str(dp_id), node_name=node.name,
                 files=[{"id": str(r.id), "name": r.file_name, "size": r.size, "sha256": r.sha256} for r in rows])
    return rows


def listed(db: Session, dp_id: uuid.UUID) -> list[DpApprovalFile]:
    return list(db.scalars(select(DpApprovalFile).where(DpApprovalFile.dp_id == dp_id)
                           .order_by(DpApprovalFile.uploaded_at.desc())))


def get(db: Session, dp_id: uuid.UUID, file_id: uuid.UUID) -> DpApprovalFile:
    row = db.scalar(select(DpApprovalFile).options(undefer(DpApprovalFile.content))
                    .where(DpApprovalFile.id == file_id, DpApprovalFile.dp_id == dp_id))
    if row is None:
        raise NotFound("No such approval file.")
    return row
