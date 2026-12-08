"""project voice

Revision ID: a8c4e7d1b2f6
Revises: f2b6d9e4a311
Create Date: 2026-12-05 14:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a8c4e7d1b2f6'
down_revision: Union[str, Sequence[str], None] = 'f2b6d9e4a311'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('projects', sa.Column('voice', sa.String(16), server_default='', nullable=False))


def downgrade() -> None:
    op.drop_column('projects', 'voice')
