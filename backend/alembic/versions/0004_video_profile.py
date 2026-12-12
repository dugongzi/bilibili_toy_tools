"""Add upstream video details to both spaces."""
from alembic import op
import sqlalchemy as sa

revision = '0004_video_profile'
down_revision = '0003_creator_profile'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('work_videos', 'benchmark_videos'):
        op.add_column(table, sa.Column('cover_url', sa.String(2048), nullable=False, server_default=''))
        op.add_column(table, sa.Column('description', sa.Text(), nullable=False, server_default=''))
        op.add_column(table, sa.Column('duration', sa.Integer(), nullable=False, server_default='0'))
        op.add_column(table, sa.Column('owner_uid', sa.String(32), nullable=False, server_default=''))
        op.add_column(table, sa.Column('owner_name', sa.String(200), nullable=False, server_default=''))
        op.add_column(table, sa.Column('owner_avatar_url', sa.String(2048), nullable=False, server_default=''))
        op.add_column(table, sa.Column('stat', sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
        op.add_column(table, sa.Column('owner', sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
        for metric in ('danmaku', 'reply', 'favorite', 'coin', 'share'):
            op.add_column(table, sa.Column(metric, sa.BigInteger(), nullable=False, server_default='0'))
    op.add_column('work_videos', sa.Column('likes', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('benchmark_videos', sa.Column('category', sa.String(120), nullable=False, server_default='未分类'))


def downgrade():
    op.drop_column('benchmark_videos', 'category')
    op.drop_column('work_videos', 'likes')
    for table in ('benchmark_videos', 'work_videos'):
        for column in ('share', 'coin', 'favorite', 'reply', 'danmaku', 'owner', 'stat', 'owner_avatar_url', 'owner_name', 'owner_uid', 'duration', 'description', 'cover_url'):
            op.drop_column(table, column)
