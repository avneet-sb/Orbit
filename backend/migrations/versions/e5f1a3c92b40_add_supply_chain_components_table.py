"""add_supply_chain_components_table

Revision ID: e5f1a3c92b40
Revises: d4b9f2a18c30
Create Date: 2026-12-22 14:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'e5f1a3c92b40'
down_revision: Union[str, None] = 'd4b9f2a18c30'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'supply_chain_components',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('component_id', sa.String(length=64), nullable=False),
        sa.Column('component_type', sa.String(length=32), nullable=False),
        sa.Column('display_name', sa.String(length=128), nullable=False),
        sa.Column('active_state', sa.String(length=32), nullable=False),
        sa.Column('clean_version', sa.String(length=32), nullable=False),
        sa.Column('compromised_version', sa.String(length=32), nullable=False),
        sa.Column('active_version', sa.String(length=32), nullable=False),
        sa.Column('provenance_source', sa.String(length=255), nullable=False),
        sa.Column('sha256_digest', sa.String(length=64), nullable=False),
        sa.Column('trusted', sa.Boolean(), nullable=False),
        sa.Column('clean_config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('compromised_config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('active_config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('configuration_changes', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('is_seeded', sa.Boolean(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(
            "component_type IN ('integration', 'tool', 'dependency', 'agent_config')",
            name='ck_supply_chain_components_type',
        ),
        sa.CheckConstraint(
            "active_state IN ('clean', 'compromised')",
            name='ck_supply_chain_components_state',
        ),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_supply_chain_components_active_state'),
        'supply_chain_components',
        ['active_state'],
        unique=False,
    )
    op.create_index(
        op.f('ix_supply_chain_components_component_id'),
        'supply_chain_components',
        ['component_id'],
        unique=True,
    )
    op.create_index(
        op.f('ix_supply_chain_components_component_type'),
        'supply_chain_components',
        ['component_type'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f('ix_supply_chain_components_component_type'), table_name='supply_chain_components')
    op.drop_index(op.f('ix_supply_chain_components_component_id'), table_name='supply_chain_components')
    op.drop_index(op.f('ix_supply_chain_components_active_state'), table_name='supply_chain_components')
    op.drop_table('supply_chain_components')
