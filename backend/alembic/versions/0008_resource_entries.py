"""Persist short resource entry codes for work videos."""
from alembic import op
import sqlalchemy as sa

revision = '0008_resource_entries'
down_revision = '0007_skill_links'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'resource_entries',
        sa.Column('code', sa.String(16), primary_key=True),
        sa.Column('video_id', sa.Uuid(), sa.ForeignKey('work_videos.id', ondelete='CASCADE'), nullable=False, unique=True),
    )
    op.create_index('ix_resource_entries_video_id', 'resource_entries', ['video_id'])


def downgrade():
    op.drop_index('ix_resource_entries_video_id', table_name='resource_entries')
    op.drop_table('resource_entries')
