"""Add private work categories and shared benchmark video categories."""
from alembic import op
import sqlalchemy as sa

revision = '0005_resource_categories'
down_revision = '0004_video_profile'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('work_creator_category_definitions', 'work_video_category_definitions', 'benchmark_video_category_definitions'):
        columns = [sa.Column('id', sa.Uuid(), primary_key=True),
                   sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
                   sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
                   sa.Column('version', sa.Integer(), nullable=False),
                   sa.Column('name', sa.String(120), nullable=False)]
        if table.startswith('work_'):
            columns.extend([sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id'), nullable=False),
                            sa.UniqueConstraint('user_id', 'name')])
        else:
            columns.extend([sa.Column('created_by', sa.Uuid(), sa.ForeignKey('users.id'), nullable=False),
                            sa.Column('updated_by', sa.Uuid(), sa.ForeignKey('users.id'), nullable=False),
                            sa.UniqueConstraint('name')])
        op.create_table(table, *columns)
        if table.startswith('work_'):
            op.create_index(f'ix_{table}_user_id', table, ['user_id'])
    for table, resource, field, category in (
        ('work_creator_categories', 'work_creators', 'creator_id', 'work_creator_category_definitions'),
        ('work_video_categories', 'work_videos', 'video_id', 'work_video_category_definitions'),
        ('benchmark_video_categories', 'benchmark_videos', 'video_id', 'benchmark_video_category_definitions'),
    ):
        op.create_table(table,
                        sa.Column(field, sa.Uuid(), sa.ForeignKey(f'{resource}.id', ondelete='CASCADE'), primary_key=True),
                        sa.Column('category_id', sa.Uuid(), sa.ForeignKey(f'{category}.id', ondelete='CASCADE'), primary_key=True))


def downgrade():
    for table in ('benchmark_video_categories', 'work_video_categories', 'work_creator_categories',
                  'benchmark_video_category_definitions', 'work_video_category_definitions', 'work_creator_category_definitions'):
        op.drop_table(table)
