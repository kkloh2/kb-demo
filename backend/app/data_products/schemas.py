import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.core.limits import TEXT_MAX
from app.core.paging import Page


# --------------------------------------------------------------------------- business domains


class BusinessDomainIn(BaseModel):
    name: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=TEXT_MAX)


class BusinessDomainPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=TEXT_MAX)


class DpPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=TEXT_MAX)


class BusinessDomainOut(BaseModel):
    id: uuid.UUID
    node_id: int
    name: str
    description: str
    products: int = Field(description="Data products connected to it")
    created_by: str | None
    created_at: datetime
    updated_by: str | None
    updated_at: datetime = Field(description="When its name or description last changed")
    permissions: list[str] = Field(default_factory=list, description="Yours on the business domain (data_products.*)")


class BusinessDomainStatsOut(BaseModel):
    """Across every business domain (not just this page)."""

    business_domains: int
    products: int = Field(description="Connections to data products, across all of them")
    updated_24h: int = Field(description="Business domains whose name or description changed in the last 24 hours")


class ConnectedDpOut(BaseModel):
    """A data product connected to a business domain."""

    dp_id: uuid.UUID
    name: str
    product_domain: str
    product_status: str
    connected_by: str | None
    connected_at: datetime
    can_open: bool = Field(description="You can view this data product yourself")


class DpCandidateOut(BaseModel):
    dp_id: uuid.UUID
    name: str
    product_domain: str
    product_status: str
    updated_at: datetime


class ConnectDpsIn(BaseModel):
    dp_ids: list[uuid.UUID] = Field(min_length=1, max_length=500, description="All or none")


class BusinessDomainListOut(Page[BusinessDomainOut]):
    can_create: bool = Field(description="May create, change and delete business domains (and create data products)")
    stats: BusinessDomainStatsOut


# --------------------------------------------------------------------------- contracts


class ColumnOut(BaseModel):
    name: str
    type: str | None = Field(description="The physical type the contract gives, if any")
    required: bool


class ContractTableOut(BaseModel):
    name: str
    physical_name: str = Field(description="In the warehouse, e.g. sales.orders")
    columns: list[ColumnOut]


class PortReviewOut(BaseModel):
    """A port of the product and the contract uploaded for it."""

    kind: str = Field(description="INPUT or OUTPUT")
    port_name: str
    contract_id: str = Field(description="The id the port names (the contract's own id)")
    file_name: str
    contract_name: str
    contract_version: str
    tables: list[ContractTableOut]


class ContractsOut(BaseModel):
    """What the contracts say, as the portal reads them: for reviewing before creating."""

    product_id: str
    product_name: str
    product_version: str
    product_status: str
    product_domain: str = Field(description="As the product contract gives it (not a portal domain)")
    product_tenant: str
    description: str
    owners: list[str]
    ports: list[PortReviewOut]


# --------------------------------------------------------------------------- data products


class NewDpOut(BaseModel):
    """The id a new data product will have (shown while creating it)."""

    id: uuid.UUID


class DpIn(BaseModel):
    """Its name and description come from the product contract."""

    id: uuid.UUID = Field(description="From GET /data-products/new-id: the data product gets this id")
    business_domain_id: uuid.UUID | None = Field(None, description="Optional: a business domain to connect it to; "
                                                 "without it, the business domain named like the product contract's "
                                                 "domain, if there is one")


class DpOut(BaseModel):
    id: uuid.UUID
    node_id: int = Field(description="Its access node, for /api/nodes/{node_id}/grants")
    name: str
    product_domain: str = Field(description="The product contract's domain, as it gives it")
    product_status: str = Field(description="The product contract's status, e.g. active or draft")
    description: str
    contract_product_id: str = Field(description="The product contract's own id")
    contract_version: str = Field(description="The product contract's version")
    tables: int = Field(description="Tables its output ports give")
    created_by: str | None
    created_at: datetime
    updated_by: str | None
    updated_at: datetime = Field(description="When its name or description last changed")
    permissions: list[str]


class ContractFileOut(BaseModel):
    id: uuid.UUID
    kind: str = Field(description="PRODUCT, INPUT or OUTPUT")
    port_name: str = Field(description="The port it's the contract of (empty for the product contract)")
    contract_ref: str = Field(description="The contract's own id")
    file_name: str
    size: int
    sha256: str
    uploaded_by: str | None
    uploaded_at: datetime


class MemberInfoOut(BaseModel):
    lan_id: str
    name: str
    role: str


class LabelledOut(BaseModel):
    label: str
    text: str


class DefinitionOut(BaseModel):
    type: str
    url: str
    description: str


class PropertyOut(BaseModel):
    property: str
    value: str = Field(description="As one line of text (lists joined with commas)")
    description: str


class SpecificationOut(BaseModel):
    """From the product contract (ODPS v1, read when shown). Missing fields are empty."""

    name: str
    version: str
    status: str
    domain: str
    tenant: str
    tags: list[str]
    description: list[LabelledOut] = Field(description="Purpose, Usage, Limitations; or one Description")
    authoritative_definitions: list[DefinitionOut]
    input_ports: list[str] = Field(description="Their names")
    output_ports: list[str] = Field(description="Their names")
    team_name: str
    members: list[MemberInfoOut]
    custom_properties: list[PropertyOut]


class SchemaColumnOut(BaseModel):
    name: str
    description: str


class PortTableOut(BaseModel):
    """A table in one of a data product's input or output port contracts, for the list of its tables."""

    file_id: uuid.UUID  # the port's contract file
    schema_name: str  # the contract's name (the port's name when it has none)
    name: str
    physical_name: str
    description: str
    columns: int


class SchemaObjectOut(BaseModel):
    """A table in a port contract, with its columns and their descriptions (dc_table, dc_table_column)."""

    name: str
    physical_name: str
    description: str
    columns: list[SchemaColumnOut]


class PortContractOut(BaseModel):
    """A port's contract (read when shown) and its tables."""

    id: uuid.UUID = Field(description="The contract file (GET /{id}/contracts/{this})")
    kind: str = Field(description="INPUT or OUTPUT")
    port_name: str
    contract_id: str
    name: str
    version: str
    tables: list[SchemaObjectOut]


class DpDetailOut(DpOut):
    specification: SpecificationOut
    data_contract: list[PortContractOut] = Field(description="Each port's contract: input ports, then output ports")
    contracts: list[ContractFileOut]


class DpStatsOut(BaseModel):
    """Across every data product the person sees (not just this page)."""

    total: int
    product_domains: int = Field(description="Different domains their product contracts give")


class DpListOut(Page[DpOut]):
    can_create: bool
    stats: DpStatsOut
    business_domains: list[BusinessDomainOut] = Field(description="Every business domain you see")
    product_domains: list[str] = Field(description="The product contracts' domains, for the Domain filter")


class ApprovalFileOut(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    size: int
    sha256: str
    uploaded_by: str | None
    uploaded_at: datetime


# --------------------------------------------------------------------------- Product Monitoring


class QualityRunOut(BaseModel):
    """One quality check run of a data contract."""

    id: uuid.UUID
    started_at: datetime
    finished_at: datetime | None
    status: str = Field(description="RUNNING, PASSED or FAILED")
    total: int = Field(description="Checks in the run")
    passed: int
    failed: int
    pass_rate: float | None = Field(description="Passed checks as a percentage of all (None: no checks)")
    error: str | None = Field(description="Which checks failed, or why the run checked none")


class QualityContractOut(BaseModel):
    """A data contract (ODCS) and its last quality check run."""

    id: uuid.UUID
    odcs_id: str = Field(description="The contract's own id")
    name: str
    version: str
    products: int = Field(description="Data products you see with a port that uses it")
    last_run: QualityRunOut | None


class ContractProductOut(BaseModel):
    """A data product with a port that uses the data contract."""

    id: uuid.UUID
    name: str
    kind: str = Field(description="The port's: INPUT or OUTPUT")
    port_name: str


class QualityResultOut(BaseModel):
    """One check (quality rule) in a run's report."""

    rule_id: uuid.UUID
    name: str
    table: str = Field(description="The table's physical name")
    column: str | None = Field(description="None: a check on the table")
    status: str = Field(description="PASSED or FAILED")
    error: str | None


class QualityRunReportOut(Page[QualityResultOut]):
    """The run, and a page of its checks (?q=, ?status=, sorted)."""

    run: QualityRunOut
