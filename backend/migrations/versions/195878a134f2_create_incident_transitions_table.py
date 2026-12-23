"""create incident transitions table

Revision ID: 195878a134f2
Revises: 7a16dc3819e9
Create Date: 2026-12-22 07:40:34.743283
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '195878a134f2'
down_revision: str | Sequence[str] | None = '7a16dc3819e9'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'incident_transitions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('incident_id', sa.Uuid(), nullable=False),
        sa.Column('actor_id', sa.Uuid(), nullable=False),
        sa.Column('actor_role', sa.Enum(
            'admin', 'engineer', 'incident_manager', name='ck_incident_transitions_actor_role',
            native_enum=False, create_constraint=True,
        ), nullable=False),
        sa.Column('from_status', sa.Enum(
            'OPEN', 'INVESTIGATING', 'AWAITING_APPROVAL', 'APPROVED', 'REJECTED',
            'INVESTIGATION_FAILED', 'RESOLVED', 'CLOSED', name='ck_incident_transitions_from_status',
            native_enum=False, create_constraint=True,
        ), nullable=False),
        sa.Column('to_status', sa.Enum(
            'OPEN', 'INVESTIGATING', 'AWAITING_APPROVAL', 'APPROVED', 'REJECTED',
            'INVESTIGATION_FAILED', 'RESOLVED', 'CLOSED', name='ck_incident_transitions_to_status',
            native_enum=False, create_constraint=True,
        ), nullable=False),
        sa.Column('note', sa.Text(), nullable=False),
        sa.Column('recovery_verified', sa.Boolean(), server_default=sa.text('false'), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint(
            "recovery_verified = (to_status = 'RESOLVED')",
            name='ck_incident_transitions_recovery_verified',
        ),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_incident_transitions_incident_id'), 'incident_transitions', ['incident_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_incident_transitions_incident_id'), table_name='incident_transitions')
    op.drop_table('incident_transitions')
