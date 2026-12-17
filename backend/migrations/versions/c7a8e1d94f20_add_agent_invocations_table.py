"""add_agent_invocations_table

Revision ID: c7a8e1d94f20
Revises: 662a4ab4ba45
Create Date: 2026-12-17 12:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = 'c7a8e1d94f20'
down_revision: Union[str, None] = '662a4ab4ba45'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'agent_invocations',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('correlation_id', sa.String(length=128), nullable=False),
        sa.Column('conversation_id', sa.UUID(), nullable=True),
        sa.Column('user_id', sa.UUID(), nullable=False),
        sa.Column('sender_agent_id', sa.String(length=64), nullable=False),
        sa.Column('receiver_agent_id', sa.String(length=64), nullable=False),
        sa.Column('message_type', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=32), nullable=False),
        sa.Column('step_count', sa.Integer(), nullable=False),
        sa.Column('retry_count', sa.Integer(), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('metadata', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint("status IN ('COMPLETED', 'FAILED', 'DENIED', 'TIMEOUT')", name='ck_agent_invocations_status'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_agent_invocations_conversation_id'), 'agent_invocations', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_agent_invocations_correlation_id'), 'agent_invocations', ['correlation_id'], unique=False)
    op.create_index(op.f('ix_agent_invocations_created_at'), 'agent_invocations', ['created_at'], unique=False)
    op.create_index(op.f('ix_agent_invocations_receiver_agent_id'), 'agent_invocations', ['receiver_agent_id'], unique=False)
    op.create_index(op.f('ix_agent_invocations_sender_agent_id'), 'agent_invocations', ['sender_agent_id'], unique=False)
    op.create_index(op.f('ix_agent_invocations_status'), 'agent_invocations', ['status'], unique=False)
    op.create_index(op.f('ix_agent_invocations_user_id'), 'agent_invocations', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_agent_invocations_user_id'), table_name='agent_invocations')
    op.drop_index(op.f('ix_agent_invocations_status'), table_name='agent_invocations')
    op.drop_index(op.f('ix_agent_invocations_sender_agent_id'), table_name='agent_invocations')
    op.drop_index(op.f('ix_agent_invocations_receiver_agent_id'), table_name='agent_invocations')
    op.drop_index(op.f('ix_agent_invocations_created_at'), table_name='agent_invocations')
    op.drop_index(op.f('ix_agent_invocations_correlation_id'), table_name='agent_invocations')
    op.drop_index(op.f('ix_agent_invocations_conversation_id'), table_name='agent_invocations')
    op.drop_table('agent_invocations')
