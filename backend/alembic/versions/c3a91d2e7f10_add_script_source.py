"""add source_mode/source_text to projects and origin to script_versions

Revision ID: c3a91d2e7f10
Revises: 8492152547ce
Create Date: 2026-12-04 17:30:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c3a91d2e7f10'
down_revision: Union[str, Sequence[str], None] = '8492152547ce'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('source_mode', sa.String(length=8), server_default='topic', nullable=False))
    op.add_column('projects', sa.Column('source_text', sa.Text(), server_default='', nullable=False))
    op.add_column('script_versions', sa.Column('origin', sa.String(length=8), server_default='ai', nullable=False))


def downgrade() -> None:
    op.drop_column('script_versions', 'origin')
    op.drop_column('projects', 'source_text')
    op.drop_column('projects', 'source_mode')
