"""add pronunciations to projects

Revision ID: d7e2b4a9c118
Revises: c3a91d2e7f10
Create Date: 2026-12-04 20:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'd7e2b4a9c118'
down_revision: Union[str, Sequence[str], None] = 'c3a91d2e7f10'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('pronunciations', postgresql.JSONB(astext_type=sa.Text()),
                                        server_default='[]', nullable=False))


def downgrade() -> None:
    op.drop_column('projects', 'pronunciations')
