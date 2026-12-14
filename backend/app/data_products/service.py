"""Business domains and data products: creating them, and what a user can see. Endpoints check the
permissions:

    data_products.create   at the Data Products root (Admin group)   create business domains and data
                                                                      products; see and manage every one
    data_products.manage   on a business domain or a data product (OWNER)  change it and who it's shared with
    data_products.view     on a business domain or a data product (OWNER, VIEWER)  see it

A business domain is a BUSINESS_DOMAIN node and a data product a DATA_PRODUCT node, both under the
system's root. A business domain's owners connect data products to it (business_domain_product), as a
space's owners connect knowledge bases: one data product may be connected to many business domains.
The two are shared separately: a business domain role gives nothing on its data products, and
connecting one shares nothing. The creator of a business domain or a data product becomes its OWNER.

A data product's ports use data contracts (dp_port -> dc_odcs), which stand on their own: a
contract is stored once per id and version, the first time a data product uploads it, and later data
products with a port naming it use that one (their upload must be the same file).
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from app.audit import service as audit
from app.core.errors import Conflict, Forbidden, InvalidRequest, NotFound
from app.core.limits import TEXT_MAX
from app.data_products import approvals, contracts
from app.data_products.models import (
    BusinessDomain,
    DataProduct,
    DpOdps,
    DcTableColumn,
    DcTable,
    DcOdcs,
    BusinessDomainProduct,
    DpPort,
    DcQualityRule,
)
from app.db.base import utcnow, uuid7
from app.users import access, catalog
from app.users.catalog import SystemCode
from app.users.models import HierarchyNode, User

BUSINESS_DOMAIN_NODE = "BUSINESS_DOMAIN"
PRODUCT_NODE = "DATA_PRODUCT"

ADMIN_PERMISSIONS = frozenset({catalog.P.DP_VIEW, catalog.P.DP_MANAGE})  # what an administrator has on every product


def _clean_name(name: str, what: str) -> str:
    name = " ".join((name or "").split())
    if not name:
        raise InvalidRequest(f"Enter a {what} name.")
    if len(name) > 256:
        raise InvalidRequest(f"A {what} name is at most 256 characters.")
    return name


def _clean_description(description: str) -> str:
    description = (description or "").strip()
    if len(description) > TEXT_MAX:
        raise InvalidRequest(f"A description is at most {TEXT_MAX} characters.")
    return description


# --------------------------------------------------------------------------- business domains


def require_business_domain(db: Session, domain_id: uuid.UUID) -> tuple[BusinessDomain, HierarchyNode]:
    d = db.get(BusinessDomain, domain_id)
    node = db.get(HierarchyNode, d.node_id) if d is not None else None
    if d is None or node is None or node.deleted_at is not None:
        raise NotFound("No such business domain.")
    return d, node


def business_domains(db: Session) -> list[tuple[BusinessDomain, HierarchyNode]]:
    """Every business domain, by name."""
    return list(db.execute(
        select(BusinessDomain, HierarchyNode).join(HierarchyNode, HierarchyNode.id == BusinessDomain.node_id)
        .where(HierarchyNode.deleted_at.is_(None)).order_by(func.lower(HierarchyNode.name))
    ).all())


def product_counts(db: Session) -> dict[uuid.UUID, int]:
    """Live data products connected to each business domain."""
    return dict(db.execute(
        select(BusinessDomainProduct.business_domain_id, func.count())
        .join(DataProduct, DataProduct.id == BusinessDomainProduct.dp_id)
        .join(HierarchyNode, HierarchyNode.id == DataProduct.node_id)
        .where(HierarchyNode.deleted_at.is_(None)).group_by(BusinessDomainProduct.business_domain_id)
    ).all())


def _require_unique_business_domain(db: Session, name: str, other_than: int | None = None) -> None:
    clash = db.scalar(select(HierarchyNode.id).where(
        HierarchyNode.system_code == SystemCode.DATA_PRODUCTS, HierarchyNode.node_type == BUSINESS_DOMAIN_NODE,
        HierarchyNode.deleted_at.is_(None), func.lower(HierarchyNode.name) == name.lower(),
        *([HierarchyNode.id != other_than] if other_than else [])))
    if clash is not None:
        raise Conflict(f"There's already a business domain called {name}.")


def create_business_domain(db: Session, by: User, *, name: str, description: str = "") -> BusinessDomain:
    name = _clean_name(name, "domain")
    _require_unique_business_domain(db, name)
    root = access.root_node(db, SystemCode.DATA_PRODUCTS)
    node = HierarchyNode(system_code=root.system_code, node_type=BUSINESS_DOMAIN_NODE, parent_id=root.id, name=name,
                         created_by_id=by.id)
    db.add(node)
    db.flush()
    d = BusinessDomain(node_id=node.id, description=_clean_description(description), created_by_id=by.id,
                   updated_by_id=by.id)
    d.created_at = d.updated_at = utcnow()
    db.add(d)
    db.flush()
    audit.record(db, "dp.domain_created", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="data_domain", target_id=str(d.id), node_name=name)
    access.grant(db, by, node, access.Principal(user=by), "OWNER")
    db.commit()
    return d


def update_business_domain(db: Session, by: User, domain_id: uuid.UUID, *, name: str | None, description: str | None) -> BusinessDomain:
    d, node = require_business_domain(db, domain_id)
    changed: dict[str, str] = {}
    if name is not None:
        name = _clean_name(name, "domain")
        if name != node.name:
            _require_unique_business_domain(db, name, other_than=node.id)
            node.name = changed["name"] = name
    if description is not None and _clean_description(description) != d.description:
        d.description = changed["description"] = _clean_description(description)
    if changed:
        d.updated_at, d.updated_by_id = utcnow(), by.id
        audit.record(db, "dp.domain_updated", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                     target_type="data_domain", target_id=str(d.id), node_name=node.name, **changed)
    db.commit()
    return d


def delete_business_domain(db: Session, by: User, domain_id: uuid.UUID) -> None:
    """It disappears for everyone, with its connections; the data products themselves aren't changed.
    The node is kept (soft-deleted) for the audit trail."""
    d, node = require_business_domain(db, domain_id)
    node.deleted_at = utcnow()
    audit.record(db, "dp.domain_deleted", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="data_domain", target_id=str(d.id), node_name=node.name)
    db.commit()


# --------------------------------------------------------------------------- data products


def require_dp(db: Session, dp_id: uuid.UUID) -> tuple[DataProduct, HierarchyNode]:
    dp = db.get(DataProduct, dp_id)
    node = db.get(HierarchyNode, dp.node_id) if dp is not None else None
    if dp is None or node is None or node.deleted_at is not None:
        raise NotFound(f"No data product {dp_id}.")
    return dp, node


def create(db: Session, by: User, *, dp_id: uuid.UUID, business_domain_id: uuid.UUID | None = None, product_contract: contracts.Upload,
           input_contracts: list[contracts.Upload], output_contracts: list[contracts.Upload],
           approval_files: list[approvals.Upload]) -> DataProduct:
    """Create it from its contracts: the product contract (its name and description come from it) and
    the contract of each of its input and output ports; with its approval evidence (at least one file).
    `dp_id`: the id shown while creating it (GET /new-id), a UUIDv7 not taken yet. `business_domain_id`:
    a business domain to connect it to; without one it's connected to the business domain named like
    the product contract's `domain`, if there is one, and otherwise to none."""
    if not approval_files:
        raise InvalidRequest("Upload the approval evidence: at least one file.")
    if dp_id.version != 7:
        raise InvalidRequest("That isn't a data product id: start again to get a new one.")
    if db.get(DataProduct, dp_id) is not None:
        raise Conflict("A data product with that id already exists: start again to get a new one.")
    parsed = contracts.parse(product_contract, input_contracts, output_contracts)
    name = _clean_name(parsed.product_name, "data product")
    domain_id = business_domain_id
    if domain_id is None:
        domain_id = next((d.id for d, n in business_domains(db) if n.name.lower() == parsed.product_domain.strip().lower()), None)
    domain_node = require_business_domain(db, domain_id)[1] if domain_id else None
    root = access.root_node(db, SystemCode.DATA_PRODUCTS)
    _require_unique_product(db, name)

    node = HierarchyNode(system_code=root.system_code, node_type=PRODUCT_NODE, parent_id=root.id,
                         name=name, created_by_id=by.id)
    db.add(node)
    db.flush()
    dp = DataProduct(
        id=dp_id, node_id=node.id, description=parsed.description[:TEXT_MAX],
        contract_product_id=parsed.product_id[:256], contract_version=parsed.product_version[:64],
        product_domain=parsed.product_domain[:256], product_status=parsed.product_status[:64],
        created_by_id=by.id, updated_by_id=by.id,
    )
    dp.created_at = dp.updated_at = utcnow()
    db.add(dp)
    db.flush()
    if domain_id:
        db.add(BusinessDomainProduct(business_domain_id=domain_id, dp_id=dp.id, connected_by_id=by.id))
    db.add(DpOdps(dp_id=dp.id, file_name=product_contract.file_name, content=product_contract.text, size=product_contract.size,
                      sha256=product_contract.sha256, uploaded_by_id=by.id))
    reused = {}
    for port in parsed.ports:
        contract, reused[(port.kind, port.port_name)] = _data_contract(db, by, port)
        db.add(DpPort(dp_id=dp.id, kind=port.kind, port_name=port.port_name[:256], contract_id=contract.id))
    tables = parsed.output_tables
    approvals.add(db, by, dp.id, node, approval_files)
    access.grant(db, by, node, access.Principal(user=by), "OWNER")
    audit.record(db, "dp.created", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="data_product", target_id=str(dp.id), node_name=name, domain=domain_node.name if domain_node else "",
                 tables=[t.physical_name for t in tables],
                 product_contract={"name": product_contract.file_name, "sha256": product_contract.sha256},
                 ports=[{"kind": p.kind, "port": p.port_name, "contract": p.contract_id, "version": p.contract_version,
                         "file": p.upload.file_name, "sha256": p.upload.sha256,
                         "existing_contract": reused[(p.kind, p.port_name)]} for p in parsed.ports])
    db.commit()
    return dp


def _data_contract(db: Session, by: User, port: contracts.PortContract) -> tuple[DcOdcs, bool]:
    """The data contract for a port: the one already stored with its id and version (and whether it was),
    or a new one, with its columns and quality rules. A different file with the same id and version is
    refused: a changed contract needs a new version."""
    odcs_id, version, up = port.contract_id[:256], port.contract_version[:64], port.upload
    found = db.scalar(select(DcOdcs).where(DcOdcs.odcs_id == odcs_id, DcOdcs.version == version))
    if found is not None:
        if found.sha256 != up.sha256:
            raise Conflict(f"{up.file_name}: data contract {odcs_id} version {version or '(none)'} is already in the "
                           "portal, with different content. Give the changed contract a new version.")
        return found, True
    c = DcOdcs(id=uuid7(), odcs_id=odcs_id, version=version, name=port.contract_name[:256],
                       status=port.contract_status[:64], domain=port.contract_domain[:256],
                       tenant=port.contract_tenant[:256], api_version=port.api_version[:32], file_name=up.file_name,
                       content=up.text, size=up.size, sha256=up.sha256, uploaded_by_id=by.id)
    db.add(c)
    db.flush()  # before its columns and rules (and another port of this data product may name it too)
    db.add_all(DcTable(contract_id=c.id, position=i, name=t.name[:256], physical_name=t.physical_name[:512],
                               description=t.description or None) for i, t in enumerate(port.tables))
    db.add_all(_flatten(c, port.tables))
    db.add_all(_rules(c, port.tables))
    db.flush()
    return c, False


def _flatten(contract: DcOdcs, tables) -> list[DcTableColumn]:
    """A data contract's columns, one row each, in the contract's order."""
    return [DcTableColumn(contract_id=contract.id, table_name=t.name[:256],
                             physical_name=t.physical_name[:512], position=i, name=c.name[:256],
                             logical_type=(c.logical_type or "")[:64] or None, physical_type=(c.type or "")[:128] or None,
                             required=c.required, primary_key=c.primary_key, description=c.description or None)
            for t in tables for i, c in enumerate(t.columns)]


def _rules(contract: DcOdcs, tables) -> list[DcQualityRule]:
    """A data contract's quality rules, one row each, in the contract's order."""
    return [DcQualityRule(contract_id=contract.id, table_name=t.name[:256],
                          physical_name=t.physical_name[:512], column_name=r.column[:256] if r.column else None,
                          position=r.position, name=r.name, description=r.description or None, type=r.type,
                          metric=r.metric, arguments=r.arguments, query=r.query, operator=r.operator,
                          threshold=r.threshold, unit=r.unit, dimension=r.dimension, severity=r.severity,
                          business_impact=r.business_impact, schedule=r.schedule, scheduler=r.scheduler,
                          definition=r.definition)
            for t in tables for r in t.rules]


def _require_unique_product(db: Session, name: str, other_than: int | None = None) -> None:
    if db.scalar(select(HierarchyNode.id).where(
            HierarchyNode.system_code == SystemCode.DATA_PRODUCTS, HierarchyNode.node_type == PRODUCT_NODE,
            HierarchyNode.deleted_at.is_(None), func.lower(HierarchyNode.name) == name.lower(),
            *([HierarchyNode.id != other_than] if other_than else []))) is not None:
        raise Conflict(f"There's already a data product called {name}.")


def update(db: Session, by: User, dp_id: uuid.UUID, *, name: str | None, description: str | None) -> DataProduct:
    """Change its name (unique among data products) or description."""
    dp, node = require_dp(db, dp_id)
    changed: dict[str, str] = {}
    if name is not None:
        name = _clean_name(name, "data product")
        if name != node.name:
            _require_unique_product(db, name, other_than=node.id)
            node.name = changed["name"] = name
    if description is not None and _clean_description(description) != dp.description:
        dp.description = changed["description"] = _clean_description(description)
    if changed:
        dp.updated_at, dp.updated_by_id = utcnow(), by.id
        audit.record(db, "dp.updated", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                     target_type="data_product", target_id=str(dp.id), node_name=node.name, **changed)
    db.commit()
    return dp


def delete(db: Session, by: User, dp_id: uuid.UUID) -> None:
    """It disappears for everyone. The node is kept (soft-deleted) for the audit trail, with its
    contracts, tables and check runs."""
    dp, node = require_dp(db, dp_id)
    node.deleted_at = utcnow()
    audit.record(db, "dp.deleted", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="data_product", target_id=str(dp.id), node_name=node.name)
    db.commit()


def is_platform_admin(db: Session, user: User) -> bool:
    return access.can(db, user, catalog.P.DP_CREATE, access.root_node(db, SystemCode.DATA_PRODUCTS).id)


def permissions_on(db: Session, user: User, node: HierarchyNode, admin: bool | None = None) -> frozenset[str]:
    """On a business domain or a data product: what the user holds on it, and an administrator's."""
    held = access.permissions_at(db, user, node.id)
    return held | ADMIN_PERMISSIONS if (is_platform_admin(db, user) if admin is None else admin) else held


def visible(db: Session, user: User) -> list[tuple[DataProduct, HierarchyNode, frozenset[str]]]:
    """Every data product the user may see (administrators: every one): the product, its node and the
    user's permissions on it."""
    held = {a.node.id: a.permissions for a in access.nodes_of(db, user)}
    admin = is_platform_admin(db, user)
    rows = db.execute(
        select(DataProduct, HierarchyNode).join(HierarchyNode, HierarchyNode.id == DataProduct.node_id)
        .where(HierarchyNode.deleted_at.is_(None))
    ).all()
    out = []
    for dp, node in rows:
        perms = held.get(node.id, frozenset()) | (ADMIN_PERMISSIONS if admin else frozenset())
        if catalog.P.DP_VIEW in perms:
            out.append((dp, node, perms))
    return out


def visible_business_domains(db: Session, user: User, products: list | None = None
                    ) -> list[tuple[BusinessDomain, HierarchyNode, frozenset[str], int]]:
    """The business domains the user sees, by name: shared with them, or connected to a data product they see
    (administrators: every one). With the user's permissions on each and how many data products are
    connected to it. `products`: visible(db, user), when the caller has it already."""
    held = {a.node.id: a.permissions for a in access.nodes_of(db, user)}
    admin = is_platform_admin(db, user)
    seen = {dp.id for dp, *_ in (visible(db, user) if products is None else products)}
    reached = set(db.scalars(select(BusinessDomainProduct.business_domain_id).where(BusinessDomainProduct.dp_id.in_(seen)))) if seen else set()
    counts = product_counts(db)
    out = []
    for d, node in business_domains(db):
        perms = held.get(node.id, frozenset()) | (ADMIN_PERMISSIONS if admin else frozenset())
        if admin or catalog.P.DP_VIEW in perms or d.id in reached:
            out.append((d, node, perms, counts.get(d.id, 0)))
    return out


def require_visible_business_domain(db: Session, user: User, domain_id: uuid.UUID
                           ) -> tuple[BusinessDomain, HierarchyNode, frozenset[str], int]:
    for row in visible_business_domains(db, user):
        if row[0].id == domain_id:
            return row
    require_business_domain(db, domain_id)  # 404 when there's no such domain at all
    raise Forbidden("You don't have access to this business domain.")


# --------------------------------------------------------------------------- domain connections


def connected(db: Session, user: User, domain: BusinessDomain
              ) -> list[tuple[BusinessDomainProduct, DataProduct, HierarchyNode, bool]]:
    """The live data products connected to the business domain, each with whether the user may open it."""
    rows = db.execute(
        select(BusinessDomainProduct, DataProduct, HierarchyNode)
        .join(DataProduct, DataProduct.id == BusinessDomainProduct.dp_id)
        .join(HierarchyNode, HierarchyNode.id == DataProduct.node_id)
        .where(BusinessDomainProduct.business_domain_id == domain.id, HierarchyNode.deleted_at.is_(None))
    ).all()
    seen = {dp.id for dp, *_ in visible(db, user)}
    return [(link, dp, node, dp.id in seen) for link, dp, node in rows]


def candidates(db: Session, user: User, domain: BusinessDomain) -> list[tuple[DataProduct, HierarchyNode]]:
    """Data products the user can open that aren't connected yet (the caller searches and pages)."""
    have = set(db.scalars(select(BusinessDomainProduct.dp_id).where(BusinessDomainProduct.business_domain_id == domain.id)))
    return [(dp, node) for dp, node, _ in visible(db, user) if dp.id not in have]


def connect(db: Session, by: User, domain: BusinessDomain, node: HierarchyNode, dp_id: uuid.UUID) -> BusinessDomainProduct:
    """Only one the person connecting can open themselves. The caller commits."""
    dp, dp_node = require_dp(db, dp_id)
    if catalog.P.DP_VIEW not in permissions_on(db, by, dp_node):
        raise Forbidden("You can only connect data products you can open.")
    if db.scalar(select(BusinessDomainProduct.id).where(BusinessDomainProduct.business_domain_id == domain.id,
                                                  BusinessDomainProduct.dp_id == dp.id)) is not None:
        raise Conflict(f"{dp_node.name} is already connected to this business domain.")
    link = BusinessDomainProduct(business_domain_id=domain.id, dp_id=dp.id, connected_by_id=by.id)
    db.add(link)
    db.flush()
    audit.record(db, "dp.domain_connected", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="data_product", target_id=str(dp.id), domain_name=node.name, product_name=dp_node.name)
    return link


def disconnect(db: Session, by: User, domain: BusinessDomain, node: HierarchyNode, dp_id: uuid.UUID) -> None:
    """The data product itself isn't changed. The caller commits."""
    link = db.scalar(select(BusinessDomainProduct).where(BusinessDomainProduct.business_domain_id == domain.id,
                                                   BusinessDomainProduct.dp_id == dp_id))
    if link is None:
        raise NotFound("That data product isn't connected to this business domain.")
    dp = db.get(DataProduct, dp_id)
    dp_node = db.get(HierarchyNode, dp.node_id) if dp else None
    db.delete(link)
    audit.record(db, "dp.domain_disconnected", actor_id=by.id, system_code=node.system_code, node_id=node.id,
                 target_type="data_product", target_id=str(dp_id), domain_name=node.name,
                 product_name=dp_node.name if dp_node else None)


def table_counts(db: Session, dp_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """How many tables each data product's output ports give."""
    if not dp_ids:
        return {}
    return dict(db.execute(
        select(DpPort.dp_id, func.count(func.distinct(DcTable.physical_name)))
        .join(DcTable, DcTable.contract_id == DpPort.contract_id)
        .where(DpPort.dp_id.in_(dp_ids), DpPort.kind == "OUTPUT")
        .group_by(DpPort.dp_id)).all())


def product_contract(db: Session, dp_id: uuid.UUID) -> DpOdps | None:
    """Its product contract (ODPS), with its content."""
    return db.scalar(select(DpOdps).options(undefer(DpOdps.content))
                     .where(DpOdps.dp_id == dp_id))


def ports(db: Session, dp_id: uuid.UUID) -> list[tuple[DpPort, DcOdcs]]:
    """Its ports and their data contracts (with content): input ports, then output ports, each by name."""
    rows = db.execute(select(DpPort, DcOdcs).join(DcOdcs, DcOdcs.id == DpPort.contract_id)
                      .options(undefer(DcOdcs.content)).where(DpPort.dp_id == dp_id)).all()
    return sorted(((p, c) for p, c in rows), key=lambda r: (r[0].kind != "INPUT", r[0].port_name.lower()))


def port_contract(db: Session, dp_id: uuid.UUID, contract_id: uuid.UUID) -> DcOdcs:
    """A data contract one of its ports uses."""
    found = next((c for _, c in ports(db, dp_id) if c.id == contract_id), None)
    if found is None:
        raise NotFound("No such contract.")
    return found


def contract_tables(db: Session, contract_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[tuple[DcTable, int]]]:
    """Each data contract's tables in the contract's order, each with how many columns it has."""
    if not contract_ids:
        return {}
    counts = dict(((c, t), n) for c, t, n in db.execute(
        select(DcTableColumn.contract_id, DcTableColumn.physical_name, func.count())
        .where(DcTableColumn.contract_id.in_(contract_ids))
        .group_by(DcTableColumn.contract_id, DcTableColumn.physical_name)).all())
    out: dict[uuid.UUID, list[tuple[DcTable, int]]] = {}
    for t in db.scalars(select(DcTable).where(DcTable.contract_id.in_(contract_ids))
                        .order_by(DcTable.contract_id, DcTable.position)):
        out.setdefault(t.contract_id, []).append((t, counts.get((t.contract_id, t.physical_name), 0)))
    return out


def business_domain_node_of(db: Session, domain_id) -> int:
    """The access node of a business domain, for @Can(…, at=Param("domain_id", to_node=business_domain_node_of))."""
    try:
        domain_id = domain_id if isinstance(domain_id, uuid.UUID) else uuid.UUID(str(domain_id))
    except ValueError:
        raise NotFound("No such business domain.") from None
    return require_business_domain(db, domain_id)[1].id


def node_of(db: Session, dp_id) -> int:
    """The access node of a data product, for @Can(…, at=Param("dp_id", to_node=node_of))."""
    try:
        dp_id = dp_id if isinstance(dp_id, uuid.UUID) else uuid.UUID(str(dp_id))
    except ValueError:
        raise NotFound("No such data product.") from None
    return require_dp(db, dp_id)[1].id
