"""store normalized incident log entries

Revision ID: 6a082d8207b6
Revises: 1ee1d9ee6946
Create Date: 2026-12-24 19:29:21.411538
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa



revision: str = '6a082d8207b6'
down_revision: str | Sequence[str] | None = '1ee1d9ee6946'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'log_entries',
        sa.Column('upload_id', sa.Uuid(), nullable=False),
        sa.Column('sequence', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=True),
        sa.Column('severity', sa.String(length=10), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(['upload_id'], ['log_uploads.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('upload_id', 'sequence'),
    )


def downgrade() -> None:
    op.drop_table('log_entries')
