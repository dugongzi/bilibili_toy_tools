"""Persist opaque remote Skill link digests."""
from alembic import op
import sqlalchemy as sa

revision = '0007_skill_links'
down_revision = '0006_qwen_config'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'skill_links',
        sa.Column('token_hash', sa.String(64), primary_key=True),
        sa.Column('video_id', sa.Uuid(), sa.ForeignKey('work_videos.id', ondelete='CASCADE'), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('task_digest', sa.String(64), nullable=False),
        sa.Column('expires_at', sa.BigInteger(), nullable=False),
        sa.CheckConstraint('position >= 0'),
    )
    op.create_index('ix_skill_links_video_id', 'skill_links', ['video_id'])
    op.create_index('ix_skill_links_expires_at', 'skill_links', ['expires_at'])


def downgrade():
    op.drop_index('ix_skill_links_expires_at', table_name='skill_links')
    op.drop_index('ix_skill_links_video_id', table_name='skill_links')
    op.drop_table('skill_links')
