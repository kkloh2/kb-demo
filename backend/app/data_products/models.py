"""Data products: tables curated into a product, described by a product contract (ODPS) and a data
contract (ODCS) for each of its input and output ports; and the business domains they're connected to.

Data products and business domains have UUIDv7 ids (what the API and links use). Each also has its own
node in app.users (node_id): BUSINESS_DOMAIN and DATA_PRODUCT, both under the Data Products root. The
node holds the name and the grants.

    business_domain          one per BUSINESS_DOMAIN node: data products connected to it (like a space
                             and its knowledge bases); what the Marketplace's catalogue is browsed by
    business_domain_product  a data product connected to a business domain; one data product may be in many
    data_product             one per DATA_PRODUCT node: its description, and the product contract's domain
                             and status (`product_domain`: the contract's own field, not a business domain)
    dp_odps                  its product contract (ODPS YAML), as uploaded
    dp_port                  each input / output port of a data product, and the data contract it uses
    dp_approval_file         the approval evidence (at least one; kept here in the database)
    dc_odcs                  a data contract (ODCS YAML), on its own: one per contract id and version,
                             whichever data products use it; with what its header gives (name, status, ...)
    dc_table                 every table of every data contract, in the contract's order
    dc_table_column          every column of every data contract's tables, flattened: one row each
    dc_quality_rule          every data quality rule of every data contract, flattened: one row each (on a
                             table, or one of its columns); what Product Monitoring checks
    dc_quality_run           one quality check run of a data contract: when, its status, how many checks
                             passed and failed, which ones failed, and each rule's result

dp_ tables belong to a data product; dc_ to a data contract (which no data product owns); business_
domains stand on their own.

Access comes from the nodes' grants (app.users): OWNER manages, VIEWER looks.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, Index, LargeBinary, String, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, deferred, mapped_column

from app.db.base import Base, UTCDateTime, utcnow, uuid7


class BusinessDomain(Base):
    __tablename__ = "business_domain"
    __table_args__ = (CheckConstraint("length(description) <= 500", name="ck_business_domain_description"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")  # TEXT_MAX (app/core/limits.py)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # When and by whom its name or description last changed (its data products don't count).
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DataProduct(Base):
    __tablename__ = "data_product"
    __table_args__ = (
        CheckConstraint("length(description) <= 500", name="ck_dp_description"),
        Index("ix_data_product_product_domain", "product_domain"),
        Index("ix_data_product_product_status", "product_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    node_id: Mapped[int] = mapped_column(ForeignKey("hierarchy_node.id"), unique=True)
    description: Mapped[str] = mapped_column(String(500), default="")  # TEXT_MAX (app/core/limits.py)
    # From the product contract (ODPS): its own id and version, for reference.
    contract_product_id: Mapped[str] = mapped_column(String(256), default="")
    contract_version: Mapped[str] = mapped_column(String(64), default="")
    # Also read from it when created, for listing, filtering and sorting: its domain and status (as the
    # contract gives them; the name is the node's). The YAML itself is kept in dp_odps.
    product_domain: Mapped[str] = mapped_column(String(256), default="", server_default="")
    product_status: Mapped[str] = mapped_column(String(64), default="", server_default="")
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    # When and by whom its details last changed (check runs don't count).
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))


class BusinessDomainProduct(Base):
    """A data product connected to a business domain by one of the business domain's owners. One data
    product may be connected to many business domains. Deleting either hides the connection (both are
    soft deleted)."""

    __tablename__ = "business_domain_product"
    __table_args__ = (UniqueConstraint("business_domain_id", "dp_id", name="uq_business_domain_product"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    business_domain_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("business_domain.id", ondelete="CASCADE"), index=True)
    dp_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("data_product.id", ondelete="CASCADE"), index=True)
    connected_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    connected_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DpOdps(Base):
    """A data product's product contract (Open Data Product Standard) as uploaded (YAML text): one per
    data product (its id and version are data_product.contract_product_id and contract_version). Port
    contracts are data contracts, kept on their own in dc_odcs."""

    __tablename__ = "dp_odps"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    dp_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("data_product.id", ondelete="CASCADE"), index=True, unique=True)
    file_name: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = deferred(mapped_column(Text, nullable=False))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DcOdcs(Base):
    """A data contract (Open Data Contract Standard): one per contract id (`odcs_id`) and version, as first
    uploaded, whichever data products' ports use it (dp_port). Not tied to a data product: a port names
    it by id. The YAML is kept here with what its header gives."""

    __tablename__ = "dc_odcs"
    __table_args__ = (UniqueConstraint("odcs_id", "version", name="uq_dc_odcs_version"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    odcs_id: Mapped[str] = mapped_column(String(256))  # the contract's own id (what ports name)
    version: Mapped[str] = mapped_column(String(64), default="")
    name: Mapped[str] = mapped_column(String(256), default="")
    status: Mapped[str] = mapped_column(String(64), default="")
    domain: Mapped[str] = mapped_column(String(256), default="")
    tenant: Mapped[str] = mapped_column(String(256), default="")
    api_version: Mapped[str] = mapped_column(String(32), default="")
    file_name: Mapped[str] = mapped_column(String(255))
    content: Mapped[str] = deferred(mapped_column(Text, nullable=False))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DpPort(Base):
    """An input or output port of a data product (as its product contract names it) and the data
    contract it uses. Many ports, of many data products, may use one data contract."""

    __tablename__ = "dp_port"
    __table_args__ = (
        CheckConstraint("kind IN ('INPUT', 'OUTPUT')", name="ck_dp_port_kind"),
        UniqueConstraint("dp_id", "kind", "port_name", name="uq_dp_port"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    dp_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("data_product.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # INPUT or OUTPUT
    port_name: Mapped[str] = mapped_column(String(256))
    contract_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("dc_odcs.id", ondelete="RESTRICT"), index=True)


class DcTable(Base):
    """One table (ODCS schema object) of a data contract, read from its YAML when it is first uploaded, in
    the contract's order (`position`, from 0). Its columns are in dc_table_column (same contract_id
    and physical_name)."""

    __tablename__ = "dc_table"
    __table_args__ = (
        UniqueConstraint("contract_id", "physical_name", name="uq_dc_table"),
        Index("ix_dc_table_contract", "contract_id", "position"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("dc_odcs.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column()
    name: Mapped[str] = mapped_column(String(256))  # the contract's name for the table
    physical_name: Mapped[str] = mapped_column(String(512))  # in the warehouse, e.g. "sales.orders"
    description: Mapped[str | None] = mapped_column(Text)


class DcTableColumn(Base):
    """One column of one table in a data contract, flattened from its YAML when it is first uploaded: in
    the contract's order (`position`, from 0), as the contract gives it."""

    __tablename__ = "dc_table_column"
    __table_args__ = (
        UniqueConstraint("contract_id", "physical_name", "name", name="uq_dc_table_column"),
        Index("ix_dc_table_column_table", "contract_id", "physical_name", "position"),
        Index("ix_dc_table_column_name", "name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    contract_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("dc_odcs.id", ondelete="CASCADE"))
    table_name: Mapped[str] = mapped_column(String(256))  # the contract's name for the table
    physical_name: Mapped[str] = mapped_column(String(512))  # in the warehouse, e.g. "sales.orders"
    position: Mapped[int] = mapped_column()
    name: Mapped[str] = mapped_column(String(256))
    logical_type: Mapped[str | None] = mapped_column(String(64))  # e.g. string, integer
    physical_type: Mapped[str | None] = mapped_column(String(128))  # e.g. VARCHAR(36)
    required: Mapped[bool] = mapped_column(default=False)
    primary_key: Mapped[bool] = mapped_column(default=False)
    description: Mapped[str | None] = mapped_column(Text)


class DcQualityRule(Base):
    """One data quality rule of a table in a data contract (ODCS `quality`), flattened from its YAML when
    the contract is first uploaded: on the table (`column_name` None) or one of its columns, in the
    contract's order (`position`, from 0 within the table). `definition` keeps the rule as written."""

    __tablename__ = "dc_quality_rule"
    __table_args__ = (
        CheckConstraint("type IN ('library', 'sql', 'text', 'custom')", name="ck_dc_quality_rule_type"),
        Index("ix_dc_quality_rule_table", "contract_id", "physical_name", "position"),
        Index("ix_dc_quality_rule_dimension", "dimension"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    contract_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("dc_odcs.id", ondelete="CASCADE"))
    table_name: Mapped[str] = mapped_column(String(256))
    physical_name: Mapped[str] = mapped_column(String(512))
    column_name: Mapped[str | None] = mapped_column(String(256))  # None: on the table
    position: Mapped[int] = mapped_column()
    name: Mapped[str] = mapped_column(String(256), default="")
    description: Mapped[str | None] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(16))  # library, sql, text or custom
    metric: Mapped[str | None] = mapped_column(String(64))  # library: nullValues, invalidValues, rowCount, ...
    arguments: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))  # library: e.g. {"validValues": [...]}
    query: Mapped[str | None] = mapped_column(Text)  # sql
    operator: Mapped[str | None] = mapped_column(String(32))  # mustBe, mustBeLessThan, mustBeBetween, ...
    threshold: Mapped[object | None] = mapped_column(JSON(none_as_null=True))  # a number, or [low, high]
    unit: Mapped[str | None] = mapped_column(String(32))  # rows, percent, ...
    dimension: Mapped[str | None] = mapped_column(String(32))  # completeness, uniqueness, ...
    severity: Mapped[str | None] = mapped_column(String(32))
    business_impact: Mapped[str | None] = mapped_column(String(64))
    schedule: Mapped[str | None] = mapped_column(String(128))  # e.g. a cron expression
    scheduler: Mapped[str | None] = mapped_column(String(64))
    definition: Mapped[dict] = mapped_column(JSON)


QUALITY_RUN_STATUSES = ("RUNNING", "PASSED", "FAILED")


class DcQualityRun(Base):
    """One quality check run of a data contract (Product Monitoring). Runs are made by the check job,
    outside the portal: it reads dc_quality_rule and writes the run, with each rule's result in `results`:
    [{"rule_id": "<dc_quality_rule.id>", "status": "PASSED" | "FAILED", "error": "why it failed" | null}].
    `total` = `passed` + `failed`; `error` says which checks failed (or why the run couldn't check any)."""

    __tablename__ = "dc_quality_run"
    __table_args__ = (
        CheckConstraint(f"status IN {QUALITY_RUN_STATUSES}", name="ck_dc_quality_run_status"),
        Index("ix_dc_quality_run_contract", "contract_id", "started_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    contract_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("dc_odcs.id", ondelete="CASCADE"))
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    status: Mapped[str] = mapped_column(String(16), default="RUNNING")
    total: Mapped[int] = mapped_column(default=0)
    passed: Mapped[int] = mapped_column(default=0)
    failed: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None] = mapped_column(Text)
    # Loaded only for a run's report (the lists need the counts only).
    results: Mapped[list[dict]] = deferred(mapped_column(JSON, nullable=False, default=list))


class DpApprovalFile(Base):
    """One file of a data product's approval evidence. The content is loaded only when asked for."""

    __tablename__ = "dp_approval_file"
    __table_args__ = (Index("ix_dp_approval_file_dp", "dp_id", "uploaded_at"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid7)
    dp_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("data_product.id", ondelete="CASCADE"))
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(128))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary, nullable=False))
    uploaded_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
