"""chat editing: current version pointer, version parents, chat messages

Revision ID: e5c8a1f3b207
Revises: d7e2b4a9c118
Create Date: 2026-12-05 10:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = 'e5c8a1f3b207'
down_revision: Union[str, Sequence[str], None] = 'd7e2b4a9c118'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('script_versions', sa.Column('parent_version_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('fk_script_versions_parent', 'script_versions', 'script_versions',
                          ['parent_version_id'], ['id'], ondelete='SET NULL')
    op.add_column('projects', sa.Column('current_script_version_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('fk_projects_current_script_version', 'projects', 'script_versions',
                          ['current_script_version_id'], ['id'], ondelete='SET NULL')
    # Existing projects point at their latest version, and each version's parent is the one before it.
    op.execute("""
        UPDATE projects p SET current_script_version_id = (
            SELECT id FROM script_versions s WHERE s.project_id = p.id ORDER BY s.version DESC LIMIT 1)
    """)
    op.execute("""
        UPDATE script_versions s SET parent_version_id = (
            SELECT id FROM script_versions b WHERE b.project_id = s.project_id AND b.version < s.version
            ORDER BY b.version DESC LIMIT 1)
    """)
    op.create_table(
        'chat_messages',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('project_id', sa.Uuid(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('role', sa.String(16), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('edits', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('version_before_id', sa.Uuid(), sa.ForeignKey('script_versions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('version_after_id', sa.Uuid(), sa.ForeignKey('script_versions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table('chat_messages')
    op.drop_constraint('fk_projects_current_script_version', 'projects', type_='foreignkey')
    op.drop_column('projects', 'current_script_version_id')
    op.drop_constraint('fk_script_versions_parent', 'script_versions', type_='foreignkey')
    op.drop_column('script_versions', 'parent_version_id')
