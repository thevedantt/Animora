"""job queue: script_jobs, attempts on video_jobs

Revision ID: b5d2f8a3c901
Revises: a8c4e7d1b2f6
Create Date: 2026-12-05 16:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b5d2f8a3c901'
down_revision: Union[str, Sequence[str], None] = 'a8c4e7d1b2f6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('video_jobs', sa.Column('attempts', sa.Integer(), server_default='0', nullable=False))
    op.create_index('ix_video_jobs_status', 'video_jobs', ['status'])
    op.create_table(
        'script_jobs',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('project_id', sa.Uuid(), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('status', sa.String(16), server_default='queued', nullable=False),
        sa.Column('script_version_id', sa.Uuid(), sa.ForeignKey('script_versions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('error_status', sa.Integer(), nullable=True),
        sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index('ix_script_jobs_project_id', 'script_jobs', ['project_id'])
    op.create_index('ix_script_jobs_status', 'script_jobs', ['status'])


def downgrade() -> None:
    op.drop_table('script_jobs')
    op.drop_index('ix_video_jobs_status', 'video_jobs')
    op.drop_column('video_jobs', 'attempts')
