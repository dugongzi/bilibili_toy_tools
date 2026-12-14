from alembic import op
import sqlalchemy as sa

revision = '0019_auto_sync'
down_revision = '0018_proxy_recovery'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('work_creators', 'benchmark_creators'):
        for name in ('profile_synced_at', 'videos_synced_at', 'auto_sync_attempt_at'):
            op.add_column(table, sa.Column(name, sa.DateTime(timezone=True)))
    for table in ('work_videos', 'benchmark_videos'):
        op.add_column(table, sa.Column('metadata_synced_at', sa.DateTime(timezone=True)))
        op.add_column(table, sa.Column('auto_sync_attempt_at', sa.DateTime(timezone=True)))
    op.create_table('auto_sync_config',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('account_interval_hours', sa.Integer(), nullable=False),
        sa.Column('video_interval_hours', sa.Integer(), nullable=False),
        sa.Column('spacing_seconds', sa.Integer(), nullable=False),
        sa.Column('latest_limit', sa.Integer(), nullable=False),
        sa.Column('existing_limit', sa.Integer(), nullable=False),
        sa.Column('generation', sa.Integer(), nullable=False),
        sa.Column('next_run', sa.DateTime(timezone=True)),
        sa.Column('lease_id', sa.Uuid()), sa.Column('lease_until', sa.DateTime(timezone=True)),
        sa.CheckConstraint('id = 1'))
    op.create_table('auto_sync_runs',
        sa.Column('id', sa.Uuid(), primary_key=True), sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('space', sa.String(20), nullable=False), sa.Column('creator_id', sa.Uuid(), nullable=False),
        sa.Column('creator_uid', sa.String(32), nullable=False), sa.Column('creator_name', sa.String(200), nullable=False),
        sa.Column('owner_id', sa.Uuid()), sa.Column('owner_name', sa.String(120)),
        sa.Column('status', sa.String(20), nullable=False), sa.Column('finished_at', sa.DateTime(timezone=True)),
        sa.Column('details', sa.JSON(), nullable=False))


def downgrade():
    op.drop_table('auto_sync_runs')
    op.drop_table('auto_sync_config')
    for table in ('work_videos', 'benchmark_videos'):
        op.drop_column(table, 'auto_sync_attempt_at')
        op.drop_column(table, 'metadata_synced_at')
    for table in ('work_creators', 'benchmark_creators'):
        for name in ('auto_sync_attempt_at', 'videos_synced_at', 'profile_synced_at'):
            op.drop_column(table, name)
