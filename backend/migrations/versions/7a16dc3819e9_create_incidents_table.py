"""create incidents table

Revision ID: 7a16dc3819e9
Revises: 95f3eae0ff22
Create Date: 2026-12-19 21:28:48.908713
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '7a16dc3819e9'
down_revision: str | Sequence[str] | None = '95f3eae0ff22'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'incidents',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('title', sa.String(length=200), nullable=False),
        sa.Column('description', sa.Text(), nullable=False),
        sa.Column('service', sa.String(length=100), nullable=False),
        sa.Column(
            'severity',
            sa.Enum(
                'SEV-1', 'SEV-2', 'SEV-3', 'SEV-4',
                name='ck_incidents_severity', native_enum=False, create_constraint=True,
            ),
            nullable=False,
        ),
        sa.Column(
            'status',
            sa.Enum(
                'OPEN', 'INVESTIGATING', 'AWAITING_APPROVAL', 'APPROVED',
                'REJECTED', 'INVESTIGATION_FAILED', 'RESOLVED', 'CLOSED',
                name='ck_incidents_status', native_enum=False, create_constraint=True,
            ),
            server_default='OPEN',
            nullable=False,
        ),
        sa.Column('created_by_id', sa.Uuid(), nullable=False),
        sa.Column('assigned_to_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['assigned_to_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_incidents_assigned_to_id'), 'incidents', ['assigned_to_id'], unique=False)
    op.create_index(op.f('ix_incidents_created_by_id'), 'incidents', ['created_by_id'], unique=False)
    op.create_index(op.f('ix_incidents_status'), 'incidents', ['status'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_incidents_status'), table_name='incidents')
    op.drop_index(op.f('ix_incidents_created_by_id'), table_name='incidents')
    op.drop_index(op.f('ix_incidents_assigned_to_id'), table_name='incidents')
    op.drop_table('incidents')
