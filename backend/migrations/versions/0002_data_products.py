"""data products, data contracts, business domains and the Marketplace

dp_ tables belong to a data product; dc_ tables to a data contract (ODCS), which no data product owns
(a product's ports use it); business domains stand on their own.

    business_domain          business domains, each with its node (BUSINESS_DOMAIN)
    business_domain_product  a data product connected to a business domain (many to many)
    data_product             data products, each with its node (DATA_PRODUCT); the product contract's id,
                             version, domain and status
    dp_odps                  a data product's product contract (ODPS YAML), as uploaded: one per data product
    dp_port                  each input / output port of a data product, and the data contract it uses
    dp_approval_file         a data product's approval evidence
    dc_odcs                  a data contract (ODCS YAML): one per contract id and version
    dc_table                 every table of every data contract, in the contract's order
    dc_table_column          every column of those tables, one row each
    dc_quality_rule          every quality rule of every data contract, one row each
    dc_quality_run           a quality check run of a data contract (written by the check job), with each
                             rule's result (JSON)
    mkt_listing              a space or business domain in the Marketplace (published or not)
    mkt_listing_version      a version its owner declared and submitted for approval
    mkt_subscription         someone's subscription to a listing (a record only)

(Earlier migrations folded into one on 2026-12-15.)

Revision ID: 0002
Revises: 0001
Created: 2026-12-15
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.db.base

revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('dc_odcs',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('odcs_id', sa.String(length=256), nullable=False),
    sa.Column('version', sa.String(length=64), nullable=False),
    sa.Column('name', sa.String(length=256), nullable=False),
    sa.Column('status', sa.String(length=64), nullable=False),
    sa.Column('domain', sa.String(length=256), nullable=False),
    sa.Column('tenant', sa.String(length=256), nullable=False),
    sa.Column('api_version', sa.String(length=32), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
    sa.Column('uploaded_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('odcs_id', 'version', name='uq_dc_odcs_version')
    )
    op.create_table('dc_quality_rule',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('contract_id', sa.Uuid(), nullable=False),
    sa.Column('table_name', sa.String(length=256), nullable=False),
    sa.Column('physical_name', sa.String(length=512), nullable=False),
    sa.Column('column_name', sa.String(length=256), nullable=True),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=256), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('type', sa.String(length=16), nullable=False),
    sa.Column('metric', sa.String(length=64), nullable=True),
    sa.Column('arguments', sa.JSON(none_as_null=True), nullable=True),
    sa.Column('query', sa.Text(), nullable=True),
    sa.Column('operator', sa.String(length=32), nullable=True),
    sa.Column('threshold', sa.JSON(none_as_null=True), nullable=True),
    sa.Column('unit', sa.String(length=32), nullable=True),
    sa.Column('dimension', sa.String(length=32), nullable=True),
    sa.Column('severity', sa.String(length=32), nullable=True),
    sa.Column('business_impact', sa.String(length=64), nullable=True),
    sa.Column('schedule', sa.String(length=128), nullable=True),
    sa.Column('scheduler', sa.String(length=64), nullable=True),
    sa.Column('definition', sa.JSON(), nullable=False),
    sa.CheckConstraint("type IN ('library', 'sql', 'text', 'custom')", name='ck_dc_quality_rule_type'),
    sa.ForeignKeyConstraint(['contract_id'], ['dc_odcs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('dc_quality_rule', schema=None) as batch_op:
        batch_op.create_index('ix_dc_quality_rule_dimension', ['dimension'], unique=False)
        batch_op.create_index('ix_dc_quality_rule_table', ['contract_id', 'physical_name', 'position'], unique=False)

    op.create_table('dc_quality_run',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('contract_id', sa.Uuid(), nullable=False),
    sa.Column('started_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('finished_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('total', sa.Integer(), nullable=False),
    sa.Column('passed', sa.Integer(), nullable=False),
    sa.Column('failed', sa.Integer(), nullable=False),
    sa.Column('error', sa.Text(), nullable=True),
    sa.Column('results', sa.JSON(), nullable=False),
    sa.CheckConstraint("status IN ('RUNNING', 'PASSED', 'FAILED')", name='ck_dc_quality_run_status'),
    sa.ForeignKeyConstraint(['contract_id'], ['dc_odcs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('dc_quality_run', schema=None) as batch_op:
        batch_op.create_index('ix_dc_quality_run_contract', ['contract_id', 'started_at'], unique=False)

    op.create_table('dc_table',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('contract_id', sa.Uuid(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=256), nullable=False),
    sa.Column('physical_name', sa.String(length=512), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['contract_id'], ['dc_odcs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('contract_id', 'physical_name', name='uq_dc_table')
    )
    with op.batch_alter_table('dc_table', schema=None) as batch_op:
        batch_op.create_index('ix_dc_table_contract', ['contract_id', 'position'], unique=False)

    op.create_table('dc_table_column',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('contract_id', sa.Uuid(), nullable=False),
    sa.Column('table_name', sa.String(length=256), nullable=False),
    sa.Column('physical_name', sa.String(length=512), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('name', sa.String(length=256), nullable=False),
    sa.Column('logical_type', sa.String(length=64), nullable=True),
    sa.Column('physical_type', sa.String(length=128), nullable=True),
    sa.Column('required', sa.Boolean(), nullable=False),
    sa.Column('primary_key', sa.Boolean(), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['contract_id'], ['dc_odcs.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('contract_id', 'physical_name', 'name', name='uq_dc_table_column')
    )
    with op.batch_alter_table('dc_table_column', schema=None) as batch_op:
        batch_op.create_index('ix_dc_table_column_name', ['name'], unique=False)
        batch_op.create_index('ix_dc_table_column_table', ['contract_id', 'physical_name', 'position'], unique=False)

    op.create_table('business_domain',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint('length(description) <= 500', name='ck_business_domain_description'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('node_id')
    )
    op.create_table('data_product',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('description', sa.String(length=500), nullable=False),
    sa.Column('contract_product_id', sa.String(length=256), nullable=False),
    sa.Column('contract_version', sa.String(length=64), nullable=False),
    sa.Column('product_domain', sa.String(length=256), server_default='', nullable=False),
    sa.Column('product_status', sa.String(length=64), server_default='', nullable=False),
    sa.Column('created_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('updated_by_id', sa.Integer(), nullable=True),
    sa.CheckConstraint('length(description) <= 500', name='ck_dp_description'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('node_id')
    )
    with op.batch_alter_table('data_product', schema=None) as batch_op:
        batch_op.create_index('ix_data_product_product_domain', ['product_domain'], unique=False)
        batch_op.create_index('ix_data_product_product_status', ['product_status'], unique=False)

    op.create_table('business_domain_product',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('business_domain_id', sa.Uuid(), nullable=False),
    sa.Column('dp_id', sa.Uuid(), nullable=False),
    sa.Column('connected_by_id', sa.Integer(), nullable=True),
    sa.Column('connected_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['business_domain_id'], ['business_domain.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['connected_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['dp_id'], ['data_product.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_domain_id', 'dp_id', name='uq_business_domain_product')
    )
    with op.batch_alter_table('business_domain_product', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_business_domain_product_business_domain_id'), ['business_domain_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_business_domain_product_dp_id'), ['dp_id'], unique=False)

    op.create_table('dp_approval_file',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dp_id', sa.Uuid(), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('content_type', sa.String(length=128), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
    sa.Column('uploaded_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['dp_id'], ['data_product.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('dp_approval_file', schema=None) as batch_op:
        batch_op.create_index('ix_dp_approval_file_dp', ['dp_id', 'uploaded_at'], unique=False)

    op.create_table('dp_odps',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dp_id', sa.Uuid(), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('content', sa.Text(), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('uploaded_by_id', sa.Integer(), nullable=True),
    sa.Column('uploaded_at', app.db.base.UTCDateTime(), nullable=False),
    sa.ForeignKeyConstraint(['dp_id'], ['data_product.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('dp_odps', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_dp_odps_dp_id'), ['dp_id'], unique=True)

    op.create_table('dp_port',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('dp_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('port_name', sa.String(length=256), nullable=False),
    sa.Column('contract_id', sa.Uuid(), nullable=False),
    sa.CheckConstraint("kind IN ('INPUT', 'OUTPUT')", name='ck_dp_port_kind'),
    sa.ForeignKeyConstraint(['contract_id'], ['dc_odcs.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['dp_id'], ['data_product.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dp_id', 'kind', 'port_name', name='uq_dp_port')
    )
    with op.batch_alter_table('dp_port', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_dp_port_contract_id'), ['contract_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_dp_port_dp_id'), ['dp_id'], unique=False)

    op.create_table('mkt_listing',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('space_id', sa.Uuid(), nullable=True),
    sa.Column('business_domain_id', sa.Uuid(), nullable=True),
    sa.Column('node_id', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('published_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('unpublished_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('unpublished_by_id', sa.Integer(), nullable=True),
    sa.Column('created_at', app.db.base.UTCDateTime(), nullable=False),
    sa.CheckConstraint("(kind = 'KNOWLEDGE' AND space_id IS NOT NULL AND business_domain_id IS NULL) OR (kind = 'DATA' AND business_domain_id IS NOT NULL AND space_id IS NULL)", name='ck_mkt_listing_item'),
    sa.CheckConstraint("kind IN ('DATA', 'KNOWLEDGE')", name='ck_mkt_listing_kind'),
    sa.CheckConstraint("status IN ('PUBLISHED', 'UNPUBLISHED')", name='ck_mkt_listing_status'),
    sa.ForeignKeyConstraint(['business_domain_id'], ['business_domain.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['node_id'], ['hierarchy_node.id'], ),
    sa.ForeignKeyConstraint(['space_id'], ['space.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['unpublished_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('business_domain_id'),
    sa.UniqueConstraint('space_id')
    )
    with op.batch_alter_table('mkt_listing', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_mkt_listing_node_id'), ['node_id'], unique=False)

    op.create_table('mkt_listing_version',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('listing_id', sa.Uuid(), nullable=False),
    sa.Column('version', sa.String(length=64), nullable=False),
    sa.Column('notes', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('submitted_by_id', sa.Integer(), nullable=True),
    sa.Column('submitted_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('decided_by_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('approval_request_id', sa.Uuid(), nullable=True),
    sa.CheckConstraint("status IN ('PENDING', 'CHANGES_REQUESTED', 'APPROVED', 'REJECTED', 'WITHDRAWN')", name='ck_mkt_listing_version_status'),
    sa.CheckConstraint('length(notes) <= 500', name='ck_mkt_listing_version_notes'),
    sa.ForeignKeyConstraint(['approval_request_id'], ['approval_request.id'], ),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['listing_id'], ['mkt_listing.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['submitted_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('mkt_listing_version', schema=None) as batch_op:
        batch_op.create_index('ix_mkt_listing_version_listing', ['listing_id', 'submitted_at'], unique=False)

    op.create_table('mkt_subscription',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('listing_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('reason', sa.String(length=500), nullable=False),
    sa.Column('status', sa.String(length=24), nullable=False),
    sa.Column('version', sa.String(length=64), nullable=False),
    sa.Column('requested_at', app.db.base.UTCDateTime(), nullable=False),
    sa.Column('decided_by_id', sa.Integer(), nullable=True),
    sa.Column('decided_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('end_reason', sa.String(length=16), nullable=True),
    sa.Column('ended_by_id', sa.Integer(), nullable=True),
    sa.Column('ended_at', app.db.base.UTCDateTime(), nullable=True),
    sa.Column('approval_request_id', sa.Uuid(), nullable=True),
    sa.CheckConstraint("end_reason IS NULL OR end_reason IN ('CANCELLED', 'REVOKED', 'UNPUBLISHED')", name='ck_mkt_subscription_end_reason'),
    sa.CheckConstraint("status IN ('PENDING', 'CHANGES_REQUESTED', 'APPROVED', 'REJECTED', 'CANCELLED', 'ENDED')", name='ck_mkt_subscription_status'),
    sa.CheckConstraint('length(reason) <= 500', name='ck_mkt_subscription_reason'),
    sa.ForeignKeyConstraint(['approval_request_id'], ['approval_request.id'], ),
    sa.ForeignKeyConstraint(['decided_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['ended_by_id'], ['users.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['listing_id'], ['mkt_listing.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('mkt_subscription', schema=None) as batch_op:
        batch_op.create_index('ix_mkt_subscription_listing', ['listing_id', 'status'], unique=False)
        batch_op.create_index('ix_mkt_subscription_user', ['user_id', 'requested_at'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('mkt_subscription', schema=None) as batch_op:
        batch_op.drop_index('ix_mkt_subscription_user')
        batch_op.drop_index('ix_mkt_subscription_listing')

    op.drop_table('mkt_subscription')
    with op.batch_alter_table('mkt_listing_version', schema=None) as batch_op:
        batch_op.drop_index('ix_mkt_listing_version_listing')

    op.drop_table('mkt_listing_version')
    with op.batch_alter_table('mkt_listing', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_mkt_listing_node_id'))

    op.drop_table('mkt_listing')
    with op.batch_alter_table('dp_port', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_dp_port_dp_id'))
        batch_op.drop_index(batch_op.f('ix_dp_port_contract_id'))

    op.drop_table('dp_port')
    with op.batch_alter_table('dp_odps', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_dp_odps_dp_id'))

    op.drop_table('dp_odps')
    with op.batch_alter_table('dp_approval_file', schema=None) as batch_op:
        batch_op.drop_index('ix_dp_approval_file_dp')

    op.drop_table('dp_approval_file')
    with op.batch_alter_table('business_domain_product', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_business_domain_product_dp_id'))
        batch_op.drop_index(batch_op.f('ix_business_domain_product_business_domain_id'))

    op.drop_table('business_domain_product')
    with op.batch_alter_table('data_product', schema=None) as batch_op:
        batch_op.drop_index('ix_data_product_product_status')
        batch_op.drop_index('ix_data_product_product_domain')

    op.drop_table('data_product')
    op.drop_table('business_domain')
    with op.batch_alter_table('dc_table_column', schema=None) as batch_op:
        batch_op.drop_index('ix_dc_table_column_table')
        batch_op.drop_index('ix_dc_table_column_name')

    op.drop_table('dc_table_column')
    with op.batch_alter_table('dc_table', schema=None) as batch_op:
        batch_op.drop_index('ix_dc_table_contract')

    op.drop_table('dc_table')
    with op.batch_alter_table('dc_quality_run', schema=None) as batch_op:
        batch_op.drop_index('ix_dc_quality_run_contract')

    op.drop_table('dc_quality_run')
    with op.batch_alter_table('dc_quality_rule', schema=None) as batch_op:
        batch_op.drop_index('ix_dc_quality_rule_table')
        batch_op.drop_index('ix_dc_quality_rule_dimension')

    op.drop_table('dc_quality_rule')
    op.drop_table('dc_odcs')
