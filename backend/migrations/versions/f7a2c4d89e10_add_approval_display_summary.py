"""add_approval_display_summary

Revision ID: f7a2c4d89e10
Revises: e5f1a3c92b40
Create Date: 2026-12-22 14:20:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f7a2c4d89e10'
down_revision: Union[str, None] = 'e5f1a3c92b40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('approvals', sa.Column('display_summary', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('approvals', 'display_summary')
