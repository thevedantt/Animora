"""chat modes: general or script

Revision ID: f2b6d9e4a311
Revises: e5c8a1f3b207
Create Date: 2026-12-05 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f2b6d9e4a311'
down_revision: Union[str, Sequence[str], None] = 'e5c8a1f3b207'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('chat_messages', sa.Column('mode', sa.String(8), server_default='script', nullable=False))


def downgrade() -> None:
    op.drop_column('chat_messages', 'mode')
