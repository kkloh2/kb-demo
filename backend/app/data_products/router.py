"""Data product and business domain endpoints.

    GET    /api/data-products                         data_products.use (root)    a page of the ones you can see, with stats
    GET    /api/data-products/new-id                  data_products.create (root) an id for a new data product
    POST   /api/data-products/contracts/check         data_products.create (root) read the contracts for review (multipart:
                                                                                  "product_contract", "input_contracts" and
                                                                                  "output_contracts", one or more each)
    POST   /api/data-products                         data_products.create (root) create with the id from new-id (multipart:
                                                                                  "data" = DpIn as JSON, the contracts as for
                                                                                  check, "approvals" = evidence files)
    GET    /api/data-products/{id}                    data_products.view          details, specification and contracts
    PATCH  /api/data-products/{id}                    data_products.manage        change its name or description
    DELETE /api/data-products/{id}                    data_products.manage        delete it (kept on record)
    GET    /api/data-products/{id}/contracts/{file_id} data_products.view         a contract file as uploaded
    GET    /api/data-products/{id}/tables?kind=INPUT|OUTPUT  data_products.view   a page of the tables in its
                                                      input or output port contracts (schema, table, description, columns)
    GET    /api/data-products/{id}/contracts/{file_id}/columns?table=  data_products.view  a page of a
                                                      table's columns in a port contract (name, description)
    GET    /api/data-products/{id}/approvals          data_products.view          the approval evidence (no content)
    GET    /api/data-products/{id}/approvals/{file_id}/file  data_products.view   one evidence file
    GET    /api/data-products/{id}/members            data_products.manage        a page of who it's shared with
    GET    /api/data-products/{id}/members/candidates data_products.manage        a page of users and groups to share with
    POST   /api/data-products/{id}/members            data_products.manage        share with several {people, role}: all or none
    PATCH  /api/data-products/{id}/members/{grant_id} data_products.manage        change the role {role}
    DELETE /api/data-products/{id}/members/{grant_id} data_products.manage        stop sharing (never the last owner)

    GET    /api/business-domains                      data_products.use (root)    a page of the business domains you see, with stats
    POST   /api/business-domains                      data_products.create (root) create one {name, description}
    GET    /api/business-domains/{id}                 data_products.use (root)    one (one you see)
    PATCH  /api/business-domains/{id}                 manage (business domain)    change its name or description
    DELETE /api/business-domains/{id}                 manage (business domain)    delete it (its data products stay)
    GET    /api/business-domains/{id}/products        data_products.use (root)    the connected data products, paged
                                                      (one you see; can_open each)
    GET    /api/business-domains/{id}/products/candidates  manage (business domain)  a page of data products you
                                                      can open, not connected yet
    POST   /api/business-domains/{id}/products        manage (business domain)    {dp_ids}: connect ones you can open,
                                                      all or none
    DELETE /api/business-domains/{id}/products/{dp_id}  manage (business domain)  disconnect it
    GET/POST/PATCH/DELETE /api/business-domains/{id}/members[/candidates|/{grant_id}]
                                                      manage (business domain)    who it's shared with (as for a data product)

Administrators (create at the root) see and manage every business domain and data product. A business
domain and its data products are shared separately, and a business domain's owners connect data
products to it, like a space and its knowledge bases: see service.py.
"""

import urllib.parse
import uuid
from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import func, select

from app.auth.dependencies import CurrentUser
from app.core.errors import InvalidRequest, NotFound
from app.core.paging import Col, Page, Paging, contains, page_list, page_of, page_query, search_any
from app.data_products import approvals, contracts, members, service
from app.data_products.models import BusinessDomain, DataProduct, DcTableColumn, DcTable
from app.data_products.schemas import (
    ApprovalFileOut,
    ColumnOut,
    ConnectDpsIn,
    ConnectedDpOut,
    ContractFileOut,
    ContractsOut,
    ContractTableOut,
    BusinessDomainIn,
    BusinessDomainListOut,
    BusinessDomainOut,
    BusinessDomainPatch,
    BusinessDomainStatsOut,
    DpDetailOut,
    DpCandidateOut,
    DpIn,
    DpPatch,
    DpListOut,
    DpOut,
    DpStatsOut,
    SchemaColumnOut,
    SchemaObjectOut,
    SpecificationOut,
    NewDpOut,
    PortContractOut,
    PortReviewOut,
    PortTableOut,
)
from app.db.base import utcnow, uuid7
from app.db.session import Db
from app.users import access
from app.users import service as users
from app.users.authorization import Can, Param, Root
from app.users.catalog import P, SystemCode
from app.knowledge_bases.schemas import CandidateOut, MemberOut, MemberPageOut, MemberPatch, MembersAddIn
from app.users.models import HierarchyNode, User, UserGroup

router = APIRouter(prefix="/data-products", tags=["data products"])
business_domains = APIRouter(prefix="/business-domains", tags=["business domains"])
ROOT = Root(SystemCode.DATA_PRODUCTS)
DP = Param("dp_id", to_node=service.node_of)  # the data product's UUID -> its access node
DOMAIN = Param("domain_id", to_node=service.business_domain_node_of)  # the domain's UUID -> its access node
DENIED = {403: {"description": "Caller lacks the permission"}}
MISSING = {404: {"description": "No such data product"}}


def _lan(db, user_id: int | None) -> str | None:
    u = db.get(User, user_id) if user_id else None
    return u.lan_id if u else None


def _domain_out(db, d: BusinessDomain, node: HierarchyNode, perms, products: int) -> BusinessDomainOut:
    return BusinessDomainOut(id=d.id, node_id=node.id, name=node.name, description=d.description,
                     products=products, created_by=_lan(db, d.created_by_id), created_at=d.created_at,
                     updated_by=_lan(db, d.updated_by_id), updated_at=d.updated_at, permissions=sorted(perms))


def _dp_fields(db, dp: DataProduct, node: HierarchyNode, perms, tables: int) -> dict:
    return dict(
        id=dp.id, node_id=node.id, name=node.name,
        product_domain=dp.product_domain, product_status=dp.product_status,
        description=dp.description, contract_product_id=dp.contract_product_id, contract_version=dp.contract_version,
        tables=tables, created_by=_lan(db, dp.created_by_id),
        created_at=dp.created_at, updated_by=_lan(db, dp.updated_by_id), updated_at=dp.updated_at,
        permissions=sorted(perms),
    )


def _detail(db, dp_id: uuid.UUID, me: User) -> DpDetailOut:
    dp, node = service.require_dp(db, dp_id)
    perms = service.permissions_on(db, me, node)
    product = service.product_contract(db, dp_id)
    ports = service.ports(db, dp_id)
    tables = service.contract_tables(db, [c.id for _, c in ports])
    columns: dict[tuple, list[DcTableColumn]] = {}
    for col in db.scalars(select(DcTableColumn).where(DcTableColumn.contract_id.in_([c.id for _, c in ports]))
                          .order_by(DcTableColumn.position)):
        columns.setdefault((col.contract_id, col.physical_name), []).append(col)
    spec = contracts.specification(product.content if product else "")
    member = lambda m: dict(lan_id=m.lan_id, name=m.name, role=m.role)  # noqa: E731
    return DpDetailOut(
        **_dp_fields(db, dp, node, perms, service.table_counts(db, [dp_id]).get(dp_id, 0)),
        specification=SpecificationOut(
            name=spec.name, version=spec.version, status=spec.status, domain=spec.domain, tenant=spec.tenant,
            tags=list(spec.tags), description=[dict(label=lb, text=t) for lb, t in spec.description],
            authoritative_definitions=[dict(type=d.type, url=d.url, description=d.description)
                                       for d in spec.authoritative_definitions],
            input_ports=list(spec.input_ports), output_ports=list(spec.output_ports), team_name=spec.team_name,
            members=[member(m) for m in spec.members],
            custom_properties=[dict(property=p.property, value=p.value, description=p.description)
                               for p in spec.custom_properties]),
        data_contract=[
            PortContractOut(
                id=c.id, kind=port.kind, port_name=port.port_name, contract_id=c.odcs_id, name=c.name, version=c.version,
                tables=[SchemaObjectOut(name=t.name, physical_name=t.physical_name, description=t.description or "",
                                        columns=[dict(name=col.name, description=col.description or "")
                                                 for col in columns.get((c.id, t.physical_name), [])])
                        for t, _ in tables.get(c.id, [])])
            for port, c in ports],
        contracts=[ContractFileOut(id=f.id, kind="PRODUCT", port_name="", contract_ref=dp.contract_product_id,
                                   file_name=f.file_name, size=f.size, sha256=f.sha256,
                                   uploaded_by=_lan(db, f.uploaded_by_id), uploaded_at=f.uploaded_at)
                   for f in ([product] if product else [])]
                  + [ContractFileOut(id=c.id, kind=port.kind, port_name=port.port_name, contract_ref=c.odcs_id,
                                     file_name=c.file_name, size=c.size, sha256=c.sha256,
                                     uploaded_by=_lan(db, c.uploaded_by_id), uploaded_at=c.uploaded_at)
                     for port, c in ports],
    )


Files = Annotated[list[UploadFile] | None, File()]


def _read_contracts(product: UploadFile | None, inputs: list[UploadFile] | None, outputs: list[UploadFile] | None
                    ) -> tuple[contracts.Upload, list[contracts.Upload], list[contracts.Upload]]:
    if product is None:
        raise InvalidRequest("Upload the product contract.")
    if not inputs:
        raise InvalidRequest("Upload the contracts of the input ports.")
    if not outputs:
        raise InvalidRequest("Upload the contracts of the output ports.")
    if len(inputs) + len(outputs) > MAX_PORT_FILES:
        raise InvalidRequest(f"Upload at most {MAX_PORT_FILES} port contracts.")
    limit = contracts.MAX_KB * 1024 + 1
    read = lambda what, f: contracts.read(what, f.filename or "", f.file.read(limit))  # noqa: E731
    return (read("product contract", product), [read(f"input contract {f.filename}", f) for f in inputs],
            [read(f"output contract {f.filename}", f) for f in outputs])


MAX_PORT_FILES = 50


# --------------------------------------------------------------------------- list


DP_SORT = {"name": Col(lambda d: d.name), "domain": Col(lambda d: d.product_domain),
           "product_status": Col(lambda d: d.product_status), "tables": Col(lambda d: d.tables, desc=True),
           "created": Col(lambda d: d.created_at, desc=True), "updated": Col(lambda d: d.updated_at, desc=True)}


@router.get("", response_model=DpListOut, responses=DENIED)
@Can(P.DP_USE, at=ROOT)
def list_dps(db: Db, p: CurrentUser, pg: Paging,
             product_domain: Annotated[str | None, Query(description="Only those whose product contract gives "
                                                                     "this domain")] = None) -> DpListOut:
    """A page of the ones you can see (?q= name or the product contract's domain, ?product_domain=);
    `stats` covers all of them."""
    me = users.actor(db, p.lan_id)
    rows = service.visible(db, me)
    ids = [dp.id for dp, *_ in rows]
    counts = service.table_counts(db, ids)
    every = [DpOut(**_dp_fields(db, dp, node, perms, counts.get(dp.id, 0))) for dp, node, perms in rows]
    domains_given = sorted({d.product_domain for d in every if d.product_domain}, key=str.lower)
    stats = DpStatsOut(total=len(every), product_domains=len(domains_given))
    shown = [d for d in every if product_domain is None or d.product_domain == product_domain]
    items, total = page_list(shown, pg, DP_SORT, "name", lambda d, q: contains(q, d.name, d.product_domain))
    return DpListOut(
        **page_of(items, total, pg), can_create=service.is_platform_admin(db, me), stats=stats,
        business_domains=[_domain_out(db, d, n, perms, k) for d, n, perms, k in service.visible_business_domains(db, me, rows)],
        product_domains=domains_given,
    )


# --------------------------------------------------------------------------- business domains


DOMAIN_SORT = {"name": Col(lambda d: d.name), "products": Col(lambda d: d.products, desc=True),
               "updated": Col(lambda d: d.updated_at, desc=True)}


@business_domains.get("", response_model=BusinessDomainListOut, responses=DENIED)
@Can(P.DP_USE, at=ROOT)
def list_business_domains(db: Db, p: CurrentUser, pg: Paging) -> BusinessDomainListOut:
    """A page of the business domains you see (?q= name or description); `stats` covers all of them."""
    me = users.actor(db, p.lan_id)
    every = [_domain_out(db, d, n, perms, k) for d, n, perms, k in service.visible_business_domains(db, me)]
    since = utcnow() - timedelta(days=1)
    items, total = page_list(every, pg, DOMAIN_SORT, "name", lambda d, q: contains(q, d.name, d.description))
    return BusinessDomainListOut(
        **page_of(items, total, pg),
        can_create=access.can(db, me, P.DP_CREATE, access.root_node(db, SystemCode.DATA_PRODUCTS).id),
        stats=BusinessDomainStatsOut(business_domains=len(every), products=sum(d.products for d in every),
                             updated_24h=sum(1 for d in every if d.updated_at >= since)),
    )


@business_domains.post("", status_code=status.HTTP_201_CREATED, response_model=BusinessDomainOut,
             responses={**DENIED, 409: {"description": "A domain with that name exists"}})
@Can(P.DP_CREATE, at=ROOT)
def create_business_domain(body: BusinessDomainIn, db: Db, p: CurrentUser) -> BusinessDomainOut:
    me = users.actor(db, p.lan_id)
    d = service.create_business_domain(db, me, name=body.name, description=body.description)
    return _domain_out(db, *service.require_visible_business_domain(db, me, d.id))


@business_domains.get("/{domain_id}", response_model=BusinessDomainOut, responses={**DENIED, 404: {"description": "No such domain"}})
@Can(P.DP_USE, at=ROOT)
def get_business_domain(domain_id: uuid.UUID, db: Db, p: CurrentUser) -> BusinessDomainOut:
    return _domain_out(db, *service.require_visible_business_domain(db, users.actor(db, p.lan_id), domain_id))


@business_domains.patch("/{domain_id}", response_model=BusinessDomainOut,
              responses={**DENIED, 404: {"description": "No such domain"}, 409: {"description": "Name taken"}})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def update_business_domain(domain_id: uuid.UUID, body: BusinessDomainPatch, db: Db, p: CurrentUser) -> BusinessDomainOut:
    me = users.actor(db, p.lan_id)
    service.update_business_domain(db, me, domain_id, name=body.name, description=body.description)
    db.expire_all()
    return _domain_out(db, *service.require_visible_business_domain(db, me, domain_id))


@business_domains.delete("/{domain_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
               responses={**DENIED, 404: {"description": "No such domain"}})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def delete_business_domain(domain_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.delete_business_domain(db, users.actor(db, p.lan_id), domain_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- a domain's data products


CONNECTED_SORT = {"name": Col(lambda d: d.name), "domain": Col(lambda d: d.product_domain),
                  "product_status": Col(lambda d: d.product_status),
                  "connected": Col(lambda d: d.connected_at, desc=True)}
DP_CANDIDATE_SORT = {"name": Col(lambda d: d.name), "domain": Col(lambda d: d.product_domain),
                     "product_status": Col(lambda d: d.product_status),
                     "updated": Col(lambda d: d.updated_at, desc=True)}
NO_DOMAIN = {404: {"description": "No such domain"}}


@business_domains.get("/{domain_id}/products", response_model=Page[ConnectedDpOut], responses={**DENIED, **NO_DOMAIN})
@Can(P.DP_USE, at=ROOT)
def list_connected_dps(domain_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging) -> Page[ConnectedDpOut]:
    """A page of the data products connected to a domain you see (?q= name or the product contract's
    domain). `can_open`: whether you can view that data product yourself."""
    me = users.actor(db, p.lan_id)
    d, *_ = service.require_visible_business_domain(db, me, domain_id)
    every = [ConnectedDpOut(dp_id=dp.id, name=node.name, product_domain=dp.product_domain,
                            product_status=dp.product_status, connected_by=_lan(db, link.connected_by_id),
                            connected_at=link.connected_at, can_open=can_open)
             for link, dp, node, can_open in service.connected(db, me, d)]
    items, total = page_list(every, pg, CONNECTED_SORT, "name", lambda x, q: contains(q, x.name, x.product_domain))
    return Page[ConnectedDpOut](**page_of(items, total, pg))


@business_domains.get("/{domain_id}/products/candidates", response_model=Page[DpCandidateOut],
            responses={**DENIED, **NO_DOMAIN})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def dp_candidates(domain_id: uuid.UUID, db: Db, p: CurrentUser, pg: Paging) -> Page[DpCandidateOut]:
    """A page of the data products you can open that aren't connected yet (?q= name or the product
    contract's domain)."""
    d, _ = service.require_business_domain(db, domain_id)
    every = [DpCandidateOut(dp_id=dp.id, name=node.name, product_domain=dp.product_domain,
                            product_status=dp.product_status, updated_at=dp.updated_at)
             for dp, node in service.candidates(db, users.actor(db, p.lan_id), d)]
    items, total = page_list(every, pg, DP_CANDIDATE_SORT, "name", lambda x, q: contains(q, x.name, x.product_domain))
    return Page[DpCandidateOut](**page_of(items, total, pg))


@business_domains.post("/{domain_id}/products", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
             responses={**DENIED, **NO_DOMAIN, 409: {"description": "Already connected"}})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def connect_dps(domain_id: uuid.UUID, body: ConnectDpsIn, db: Db, p: CurrentUser) -> Response:
    """Connect data products you can open: all of them, or none if one can't be."""
    d, node = service.require_business_domain(db, domain_id)
    me = users.actor(db, p.lan_id)
    for dp_id in dict.fromkeys(body.dp_ids):  # an error rolls back the ones before it
        service.connect(db, me, d, node, dp_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@business_domains.delete("/{domain_id}/products/{dp_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response, responses={**DENIED, **NO_DOMAIN})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def disconnect_dp(domain_id: uuid.UUID, dp_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    d, node = service.require_business_domain(db, domain_id)
    service.disconnect(db, users.actor(db, p.lan_id), d, node, dp_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- create


@router.get("/new-id", response_model=NewDpOut, responses=DENIED)
@Can(P.DP_CREATE, at=ROOT)
def new_dp_id() -> NewDpOut:
    """An id for the data product being created (UUIDv7). Nothing is stored: creating it with this id
    (DpIn.id, required) is what takes it."""
    return NewDpOut(id=uuid7())


@router.post("/contracts/check", response_model=ContractsOut, responses={**DENIED, 422: {"description": "A contract is wrong"}})
@Can(P.DP_CREATE, at=ROOT)
def check_contracts(product_contract: Annotated[UploadFile | None, File()] = None, input_contracts: Files = None,
                    output_contracts: Files = None) -> ContractsOut:
    """Read the contracts as creating would, and say what they contain (or what's wrong): for reviewing."""
    parsed = contracts.parse(*_read_contracts(product_contract, input_contracts, output_contracts))
    return ContractsOut(
        product_id=parsed.product_id, product_name=parsed.product_name, product_version=parsed.product_version,
        product_status=parsed.product_status, product_domain=parsed.product_domain,
        product_tenant=parsed.product_tenant, description=parsed.description, owners=list(parsed.owners),
        ports=[PortReviewOut(
            kind=port.kind, port_name=port.port_name, contract_id=port.contract_id, file_name=port.upload.file_name,
            contract_name=port.contract_name, contract_version=port.contract_version,
            tables=[ContractTableOut(name=t.name, physical_name=t.physical_name,
                                     columns=[ColumnOut(name=c.name, type=c.type, required=c.required) for c in t.columns])
                    for t in port.tables]) for port in parsed.ports],
    )


@router.post("", status_code=status.HTTP_201_CREATED, response_model=DpDetailOut, responses=DENIED)
@Can(P.DP_CREATE, at=ROOT)
def create_dp(db: Db, p: CurrentUser, response: Response, data: Annotated[str, Form(description="DpIn as JSON")],
              product_contract: Annotated[UploadFile | None, File()] = None, input_contracts: Files = None,
              output_contracts: Files = None,
              approval_files: Annotated[list[UploadFile] | None, File(alias="approvals")] = None) -> DpDetailOut:
    try:
        body = DpIn.model_validate_json(data)
    except ValidationError as e:
        raise RequestValidationError(e.errors(include_url=False, include_context=False)) from None
    me = users.actor(db, p.lan_id)
    product, inputs, outputs = _read_contracts(product_contract, input_contracts, output_contracts)
    evidence = approvals.read_uploads([(f.filename or "", f.file) for f in approval_files or []])
    dp = service.create(db, me, dp_id=body.id, business_domain_id=body.business_domain_id, product_contract=product,
                        input_contracts=inputs, output_contracts=outputs, approval_files=evidence)
    response.headers["Location"] = f"/api/data-products/{dp.id}"
    db.expire_all()
    return _detail(db, dp.id, me)


# --------------------------------------------------------------------------- one data product


@router.get("/{dp_id}", response_model=DpDetailOut, responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_VIEW, at=DP)
def get_dp(dp_id: uuid.UUID, db: Db, p: CurrentUser) -> DpDetailOut:
    return _detail(db, dp_id, users.actor(db, p.lan_id))


@router.patch("/{dp_id}", response_model=DpDetailOut,
              responses={**DENIED, **MISSING, 409: {"description": "There's one with that name"}})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DP)
def update_dp(dp_id: uuid.UUID, body: DpPatch, db: Db, p: CurrentUser) -> DpDetailOut:
    me = users.actor(db, p.lan_id)
    service.update(db, me, dp_id, name=body.name, description=body.description)
    db.expire_all()
    return _detail(db, dp_id, me)


@router.delete("/{dp_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
               responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DP)
def delete_dp(dp_id: uuid.UUID, db: Db, p: CurrentUser) -> Response:
    service.delete(db, users.actor(db, p.lan_id), dp_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{dp_id}/contracts/{file_id}", response_class=Response, responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_VIEW, at=DP)
def contract_file(dp_id: uuid.UUID, file_id: uuid.UUID, db: Db) -> Response:
    service.require_dp(db, dp_id)
    product = service.product_contract(db, dp_id)
    f = product if product and product.id == file_id else service.port_contract(db, dp_id, file_id)
    disposition = f"inline; filename*=utf-8''{urllib.parse.quote(f.file_name)}"
    return Response(f.content, media_type="application/yaml; charset=utf-8",
                    headers={"Content-Disposition": disposition, "X-Content-Type-Options": "nosniff"})


TABLE_SORT = {"schema": Col(lambda t: t.schema_name), "name": Col(lambda t: t.name),
              "description": Col(lambda t: t.description), "columns": Col(lambda t: t.columns)}


@router.get("/{dp_id}/tables", response_model=Page[PortTableOut], responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_VIEW, at=DP)
def port_tables(dp_id: uuid.UUID, db: Db, pg: Paging,
                kind: Annotated[Literal["INPUT", "OUTPUT"], Query(description="Input or output ports")]) -> Page[PortTableOut]:
    """A page of the tables in its input or output port contracts, by schema then table unless sorted
    (?sort=schema|name|description|columns), searched by schema, table name or description (?q=)."""
    service.require_dp(db, dp_id)
    ports = [(port, c) for port, c in service.ports(db, dp_id) if port.kind == kind]
    found = service.contract_tables(db, [c.id for _, c in ports])
    tables = [PortTableOut(file_id=c.id, schema_name=c.name or port.port_name, name=t.name,
                           physical_name=t.physical_name, description=t.description or "", columns=n)
              for port, c in ports for t, n in found.get(c.id, [])]
    tables.sort(key=lambda t: (t.schema_name.lower(), t.name.lower()))
    rows, total = page_list(tables, pg, TABLE_SORT, "schema",
                            lambda t, s: contains(s, t.schema_name, t.name, t.physical_name, t.description))
    return Page[PortTableOut](**page_of(rows, total, pg))


COLUMN_SORT = {"position": Col(DcTableColumn.position), "name": Col(func.lower(DcTableColumn.name)),
               "description": Col(func.lower(DcTableColumn.description))}


@router.get("/{dp_id}/contracts/{file_id}/columns", response_model=Page[SchemaColumnOut],
            responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_VIEW, at=DP)
def contract_columns(dp_id: uuid.UUID, file_id: uuid.UUID, db: Db, pg: Paging,
                     table: Annotated[str, Query(description="The table's physical name")]) -> Page[SchemaColumnOut]:
    """A page of one table's columns in a port contract (dc_table_column); in the contract's order
    unless sorted (?sort=name|description), searched by name or description (?q=)."""
    service.require_dp(db, dp_id)
    service.port_contract(db, dp_id, file_id)
    if not db.scalar(select(DcTable.id).where(DcTable.contract_id == file_id,
                                                      DcTable.physical_name == table)):
        raise NotFound("No such table in this contract.")
    where = (DcTableColumn.contract_id == file_id, DcTableColumn.physical_name == table)
    query = select(DcTableColumn).where(*where)
    if pg.search:
        query = query.where(search_any(pg, DcTableColumn.name, DcTableColumn.description))
    rows, total = page_query(db, query, pg, COLUMN_SORT, "position", DcTableColumn.position)
    return Page[SchemaColumnOut](**page_of([SchemaColumnOut(name=c.name, description=c.description or "")
                                            for c in rows], total, pg))


# --------------------------------------------------------------------------- approval evidence


@router.get("/{dp_id}/approvals", response_model=list[ApprovalFileOut], responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_VIEW, at=DP)
def list_approvals(dp_id: uuid.UUID, db: Db) -> list[ApprovalFileOut]:
    service.require_dp(db, dp_id)
    return [ApprovalFileOut(id=f.id, file_name=f.file_name, content_type=f.content_type, size=f.size, sha256=f.sha256,
                            uploaded_by=_lan(db, f.uploaded_by_id), uploaded_at=f.uploaded_at)
            for f in approvals.listed(db, dp_id)]


@router.get("/{dp_id}/approvals/{file_id}/file", response_class=Response, responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_VIEW, at=DP)
def approval_file(dp_id: uuid.UUID, file_id: uuid.UUID, db: Db) -> Response:
    service.require_dp(db, dp_id)
    f = approvals.get(db, dp_id, file_id)
    disposition = f"inline; filename*=utf-8''{urllib.parse.quote(f.file_name)}"
    return Response(f.content, media_type=f.content_type,
                    headers={"Content-Disposition": disposition, "X-Content-Type-Options": "nosniff"})


# --------------------------------------------------------------------------- sharing (members)


def _member_out(db, g) -> MemberOut:
    if g.user_id is not None:
        u = db.get(User, g.user_id)
        principal = dict(principal_type="USER", principal=u.lan_id, principal_name=u.display_name or u.lan_id)
    else:
        grp = db.get(UserGroup, g.group_id)
        principal = dict(principal_type="GROUP", principal=grp.code, principal_name=grp.name)
    return MemberOut(id=g.id, role=g.role_code, granted_by=_lan(db, g.granted_by_id), granted_at=g.granted_at, **principal)


MEMBER_SORT = {"name": Col(lambda m: m.principal_name), "id": Col(lambda m: m.principal),
               "type": Col(lambda m: m.principal_type), "role": Col(lambda m: m.role), "by": Col(lambda m: m.granted_by),
               "at": Col(lambda m: m.granted_at, desc=True)}
CANDIDATE_SORT = {"name": Col(lambda c: c.name), "id": Col(lambda c: c.id), "type": Col(lambda c: c.type),
                  "detail": Col(lambda c: c.detail), "size": Col(lambda c: c.size, desc=True)}
TypeFilter = Annotated[Literal["USER", "GROUP"] | None, Query(description="Only users or only groups")]


def _members_page(db, node: HierarchyNode, pg, role: str | None, kind: str | None) -> MemberPageOut:
    every = [_member_out(db, g) for g in members.listed(db, node)]
    shown = [m for m in every if (not role or m.role == role) and (kind is None or m.principal_type == kind)]
    items, total = page_list(shown, pg, MEMBER_SORT, "name", lambda m, q: contains(q, m.principal_name, m.principal))
    return MemberPageOut(**page_of(items, total, pg), owners=sum(1 for m in every if m.role == "OWNER"))


def _candidates_page(db, node: HierarchyNode, pg, kind: str | None) -> Page[CandidateOut]:
    every = [CandidateOut(type=t, id=i, name=n, detail=d, size=z) for t, i, n, d, z in members.candidates(db, node)
             if kind is None or t == kind]
    items, total = page_list(every, pg, CANDIDATE_SORT, "name", lambda c, q: contains(q, c.name, c.id, c.detail))
    return Page[CandidateOut](**page_of(items, total, pg))


def _share(db, p, node: HierarchyNode, body: MembersAddIn) -> list[MemberOut]:
    me = users.actor(db, p.lan_id)
    added = [members.share(db, me, node, members.resolve(db, x.lan_id, x.group, node), body.role) for x in body.people]
    db.commit()  # an error above rolls back the ones before it
    return [_member_out(db, g) for g in added]


def _change(db, p, node: HierarchyNode, grant_id: int, body: MemberPatch) -> MemberOut:
    g = members.change(db, users.actor(db, p.lan_id), node, grant_id, body.role)
    db.commit()
    return _member_out(db, g)


def _unshare(db, p, node: HierarchyNode, grant_id: int) -> Response:
    members.unshare(db, users.actor(db, p.lan_id), node, grant_id)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _domain_node(db, domain_id: uuid.UUID) -> HierarchyNode:
    return service.require_business_domain(db, domain_id)[1]


def _dp_node(db, dp_id: uuid.UUID) -> HierarchyNode:
    return service.require_dp(db, dp_id)[1]


LAST_OWNER = {409: {"description": "The last owner, or already has access"}}


@business_domains.get("/{domain_id}/members", response_model=MemberPageOut, responses={**DENIED, **NO_DOMAIN})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def list_domain_members(domain_id: uuid.UUID, db: Db, pg: Paging, role: str | None = None,
                        type: TypeFilter = None) -> MemberPageOut:
    """A page of who it's shared with; ?q= name or LAN ID / group code, ?role=, ?type= USER or GROUP."""
    return _members_page(db, _domain_node(db, domain_id), pg, role, type)


@business_domains.get("/{domain_id}/members/candidates", response_model=Page[CandidateOut],
            responses={**DENIED, **NO_DOMAIN})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def domain_member_candidates(domain_id: uuid.UUID, db: Db, pg: Paging, type: TypeFilter = None) -> Page[CandidateOut]:
    return _candidates_page(db, _domain_node(db, domain_id), pg, type)


@business_domains.post("/{domain_id}/members", status_code=status.HTTP_201_CREATED, response_model=list[MemberOut],
             responses={**DENIED, **NO_DOMAIN, **LAST_OWNER})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def share_domain(domain_id: uuid.UUID, body: MembersAddIn, db: Db, p: CurrentUser) -> list[MemberOut]:
    """Share with users and groups, each with the same role: all of them, or none if one can't be added."""
    return _share(db, p, _domain_node(db, domain_id), body)


@business_domains.patch("/{domain_id}/members/{grant_id}", response_model=MemberOut,
              responses={**DENIED, **NO_DOMAIN, **LAST_OWNER})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def change_domain_member(domain_id: uuid.UUID, grant_id: int, body: MemberPatch, db: Db, p: CurrentUser) -> MemberOut:
    return _change(db, p, _domain_node(db, domain_id), grant_id, body)


@business_domains.delete("/{domain_id}/members/{grant_id}", status_code=status.HTTP_204_NO_CONTENT,
               response_class=Response, responses={**DENIED, **NO_DOMAIN, **LAST_OWNER})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DOMAIN)
def unshare_domain(domain_id: uuid.UUID, grant_id: int, db: Db, p: CurrentUser) -> Response:
    return _unshare(db, p, _domain_node(db, domain_id), grant_id)


@router.get("/{dp_id}/members", response_model=MemberPageOut, responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DP)
def list_dp_members(dp_id: uuid.UUID, db: Db, pg: Paging, role: str | None = None,
                    type: TypeFilter = None) -> MemberPageOut:
    """A page of who it's shared with; ?q= name or LAN ID / group code, ?role=, ?type= USER or GROUP."""
    return _members_page(db, _dp_node(db, dp_id), pg, role, type)


@router.get("/{dp_id}/members/candidates", response_model=Page[CandidateOut], responses={**DENIED, **MISSING})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DP)
def dp_member_candidates(dp_id: uuid.UUID, db: Db, pg: Paging, type: TypeFilter = None) -> Page[CandidateOut]:
    return _candidates_page(db, _dp_node(db, dp_id), pg, type)


@router.post("/{dp_id}/members", status_code=status.HTTP_201_CREATED, response_model=list[MemberOut],
             responses={**DENIED, **MISSING, **LAST_OWNER})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DP)
def share_dp(dp_id: uuid.UUID, body: MembersAddIn, db: Db, p: CurrentUser) -> list[MemberOut]:
    return _share(db, p, _dp_node(db, dp_id), body)


@router.patch("/{dp_id}/members/{grant_id}", response_model=MemberOut, responses={**DENIED, **MISSING, **LAST_OWNER})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DP)
def change_dp_member(dp_id: uuid.UUID, grant_id: int, body: MemberPatch, db: Db, p: CurrentUser) -> MemberOut:
    return _change(db, p, _dp_node(db, dp_id), grant_id, body)


@router.delete("/{dp_id}/members/{grant_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response,
               responses={**DENIED, **MISSING, **LAST_OWNER})
@Can(P.DP_CREATE, at=ROOT)
@Can(P.DP_MANAGE, at=DP)
def unshare_dp(dp_id: uuid.UUID, grant_id: int, db: Db, p: CurrentUser) -> Response:
    return _unshare(db, p, _dp_node(db, dp_id), grant_id)
