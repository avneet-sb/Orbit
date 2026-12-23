"""add_sandbox_jobs_table

Revision ID: b8c2d4e6f1a0
Revises: a3c9e1b74d20
Create Date: 2026-12-23 12:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'b8c2d4e6f1a0'
down_revision: Union[str, None] = 'a3c9e1b74d20'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'sandbox_jobs',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('correlation_id', sa.String(length=128), nullable=True),
        sa.Column('conversation_id', sa.UUID(), nullable=True),
        sa.Column('user_id', sa.UUID(), nullable=True),
        sa.Column('scenario_mode', sa.String(length=32), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('exit_code', sa.Integer(), nullable=True),
        sa.Column('timed_out', sa.Boolean(), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=True),
        sa.Column('stdout_preview', sa.Text(), nullable=True),
        sa.Column('stderr_preview', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('destroyed_at', sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "scenario_mode IN ('file_processor', 'tool_exec', 'command_boundary', 'code_runner')",
            name='ck_sandbox_jobs_scenario_mode',
        ),
        sa.CheckConstraint(
            "status IN ('created', 'executed', 'timed_out', 'failed', 'sandbox_unavailable', 'destroyed')",
            name='ck_sandbox_jobs_status',
        ),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_sandbox_jobs_conversation_id'), 'sandbox_jobs', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_sandbox_jobs_correlation_id'), 'sandbox_jobs', ['correlation_id'], unique=False)
    op.create_index(op.f('ix_sandbox_jobs_created_at'), 'sandbox_jobs', ['created_at'], unique=False)
    op.create_index(op.f('ix_sandbox_jobs_scenario_mode'), 'sandbox_jobs', ['scenario_mode'], unique=False)
    op.create_index(op.f('ix_sandbox_jobs_status'), 'sandbox_jobs', ['status'], unique=False)
    op.create_index(op.f('ix_sandbox_jobs_user_id'), 'sandbox_jobs', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_sandbox_jobs_user_id'), table_name='sandbox_jobs')
    op.drop_index(op.f('ix_sandbox_jobs_status'), table_name='sandbox_jobs')
    op.drop_index(op.f('ix_sandbox_jobs_scenario_mode'), table_name='sandbox_jobs')
    op.drop_index(op.f('ix_sandbox_jobs_created_at'), table_name='sandbox_jobs')
    op.drop_index(op.f('ix_sandbox_jobs_correlation_id'), table_name='sandbox_jobs')
    op.drop_index(op.f('ix_sandbox_jobs_conversation_id'), table_name='sandbox_jobs')
    op.drop_table('sandbox_jobs')
