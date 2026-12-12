"""Core persistent spaces and authentication."""
from alembic import op
import sqlalchemy as sa

revision = '0001_core'
down_revision = None
branch_labels = None
depends_on = None


def identity():
    return [sa.Column('id', sa.Uuid(), primary_key=True), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def version():
    return sa.Column('version', sa.Integer(), nullable=False)


def fk(name, target, cascade=None):
    return sa.Column(name, sa.Uuid(), sa.ForeignKey(target, ondelete=cascade), nullable=False)


def text(name, length):
    return sa.Column(name, sa.String(length), nullable=False)


def count(name):
    return sa.Column(name, sa.Integer(), nullable=False)


def upgrade():
    op.create_table('users', *identity(), text('name', 120), text('email', 254), text('password_hash', 256), sa.Column('enabled', sa.Boolean(), nullable=False), sa.UniqueConstraint('email'))
    op.create_table('sessions', sa.Column('id', sa.Uuid(), primary_key=True), fk('user_id', 'users.id', 'CASCADE'), text('token_hash', 64), sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False), sa.Column('revoked_at', sa.DateTime(timezone=True)), sa.UniqueConstraint('token_hash'))
    op.create_table('work_creators', *identity(), version(), fk('user_id', 'users.id'), text('uid', 32), text('name', 200), count('followers'), sa.UniqueConstraint('user_id', 'uid'), sa.CheckConstraint('followers >= 0'))
    op.create_table('work_videos', *identity(), version(), fk('user_id', 'users.id'), fk('creator_id', 'work_creators.id', 'CASCADE'), text('bvid', 12), text('title', 500), text('category', 120), count('views'), sa.Column('published_at', sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint('user_id', 'bvid'), sa.CheckConstraint('views >= 0'))
    op.create_table('video_tasks', *identity(), version(), fk('video_id', 'work_videos.id', 'CASCADE'), text('kind', 20), text('title', 200), text('intro', 2000), text('instruction', 20000), text('skill_name', 200), text('skill_description', 2000), text('description', 4000), count('position'), sa.CheckConstraint("kind IN ('qwen_office', 'cloud_drive')"), sa.CheckConstraint('position >= 0'))
    op.create_table('task_links', sa.Column('id', sa.Uuid(), primary_key=True), fk('task_id', 'video_tasks.id', 'CASCADE'), text('label', 200), text('url', 2048), text('code', 200), count('position'), sa.CheckConstraint('position >= 0'))
    op.create_table('benchmark_creators', *identity(), version(), text('uid', 32), text('name', 200), count('followers'), fk('created_by', 'users.id'), text('created_by_name', 120), fk('updated_by', 'users.id'), text('updated_by_name', 120), sa.UniqueConstraint('uid'), sa.CheckConstraint('followers >= 0'))
    op.create_table('benchmark_categories', *identity(), version(), text('name', 120), fk('created_by', 'users.id'), fk('updated_by', 'users.id'), sa.UniqueConstraint('name'))
    op.create_table('benchmark_videos', *identity(), version(), fk('creator_id', 'benchmark_creators.id', 'CASCADE'), text('bvid', 12), text('title', 500), count('views'), count('likes'), sa.Column('published_at', sa.DateTime(timezone=True), nullable=False), sa.UniqueConstraint('bvid'), sa.CheckConstraint('views >= 0'), sa.CheckConstraint('likes >= 0'))
    op.create_table('benchmark_creator_categories', sa.Column('creator_id', sa.Uuid(), sa.ForeignKey('benchmark_creators.id', ondelete='CASCADE'), primary_key=True), sa.Column('category_id', sa.Uuid(), sa.ForeignKey('benchmark_categories.id', ondelete='CASCADE'), primary_key=True))
    for table, columns in {
        'sessions': ['user_id'], 'work_creators': ['user_id'], 'work_videos': ['user_id', 'creator_id'],
        'video_tasks': ['video_id'], 'task_links': ['task_id'], 'benchmark_creators': ['created_by'],
        'benchmark_videos': ['creator_id'],
    }.items():
        for column in columns:
            op.create_index(f'ix_{table}_{column}', table, [column])


def downgrade():
    for table in ('benchmark_creator_categories', 'benchmark_videos', 'benchmark_categories', 'benchmark_creators', 'task_links', 'video_tasks', 'work_videos', 'work_creators', 'sessions', 'users'):
        op.drop_table(table)
