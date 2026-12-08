"""usage_events.action up to 64 characters (rpm:<model name> keys for shared per-minute limits)

Revision ID: e8a1c5f3b924
Revises: d4f6b2c8e713
Create Date: 2026-12-05
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e8a1c5f3b924'
down_revision: Union[str, Sequence[str], None] = 'd4f6b2c8e713'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("usage_events", "action", type_=sa.String(64), existing_type=sa.String(32), existing_nullable=False)


def downgrade() -> None:
    op.alter_column("usage_events", "action", type_=sa.String(32), existing_type=sa.String(64), existing_nullable=False)
