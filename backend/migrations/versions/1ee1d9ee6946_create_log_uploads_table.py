"""create log uploads table

Revision ID: 1ee1d9ee6946
Revises: 195878a134f2
Create Date: 2026-12-23 17:32:39.734960
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '1ee1d9ee6946'
down_revision: str | Sequence[str] | None = '195878a134f2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'log_uploads',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('incident_id', sa.Uuid(), nullable=False),
        sa.Column('uploaded_by_id', sa.Uuid(), nullable=False),
        sa.Column('filename', sa.String(length=255), nullable=False),
        sa.Column('format', sa.Enum(
            'text', 'json', 'jsonl', name='ck_log_uploads_format',
            native_enum=False, create_constraint=True,
        ), nullable=False),
        sa.Column('size_bytes', sa.Integer(), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('content', sa.LargeBinary(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('size_bytes BETWEEN 1 AND 10485760', name='ck_log_uploads_size'),
        sa.ForeignKeyConstraint(['incident_id'], ['incidents.id'], ondelete='RESTRICT'),
        sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('incident_id', 'format', 'sha256', name='uq_log_uploads_content'),
    )
    op.create_index(op.f('ix_log_uploads_incident_id'), 'log_uploads', ['incident_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_log_uploads_incident_id'), table_name='log_uploads')
    op.drop_table('log_uploads')
