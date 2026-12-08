"""cache entries

Revision ID: d4f6b2c8e713
Revises: c7e3a9b4d512
Create Date: 2026-12-05 18:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'd4f6b2c8e713'
down_revision: Union[str, Sequence[str], None] = 'c7e3a9b4d512'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'cache_entries',
        sa.Column('key', sa.String(64), primary_key=True),
        sa.Column('value', postgresql.JSONB(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_cache_entries_expires_at', 'cache_entries', ['expires_at'])


def downgrade() -> None:
    op.drop_table('cache_entries')
