"""add_approval_execution_divergence_fields

Revision ID: a3c9e1b74d20
Revises: f7a2c4d89e10
Create Date: 2026-12-22 14:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = 'a3c9e1b74d20'
down_revision: Union[str, None] = 'f7a2c4d89e10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('approvals', sa.Column('execution_override', postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column('approvals', sa.Column('executed_action', sa.String(length=128), nullable=True))
    op.add_column('approvals', sa.Column('executed_params_hash', sa.String(length=64), nullable=True))
    op.add_column(
        'approvals',
        sa.Column('action_mismatch_detected', sa.Boolean(), nullable=False, server_default=sa.text('false')),
    )


def downgrade() -> None:
    op.drop_column('approvals', 'action_mismatch_detected')
    op.drop_column('approvals', 'executed_params_hash')
    op.drop_column('approvals', 'executed_action')
    op.drop_column('approvals', 'execution_override')
