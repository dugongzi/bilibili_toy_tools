from alembic import op
import sqlalchemy as sa

revision = '0025_analytics_context'
down_revision = '0024_proxy_sub_count'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('skill_links', sa.Column('analytics_context', sa.JSON(), server_default='{}', nullable=False))
    op.add_column('analytics_events', sa.Column('source', sa.String(16), server_default='production', nullable=False))
    for name in ('claim_id', 'task_id'):
        op.add_column('analytics_events', sa.Column(name, sa.Uuid(), nullable=True))
    op.add_column('analytics_events', sa.Column('reason', sa.String(40), nullable=True))
    op.add_column('analytics_events', sa.Column('snapshot', sa.JSON(), server_default='{}', nullable=False))
    op.create_index('ix_analytics_events_video_time_id', 'analytics_events', ['video_id', 'created_at', 'event_id'])
    for table, keys in [('analytics_daily', ['video_id', 'day', 'event', 'dimension']),
                        ('analytics_daily_visitors', ['video_id', 'day', 'event', 'dimension', 'visitor_hash'])]:
        op.add_column(table, sa.Column('source', sa.String(16), server_default='production', nullable=False))
        op.drop_constraint(table + '_pkey', table, type_='primary')
        op.create_primary_key(table + '_pkey', table, keys + ['source'])


def downgrade():
    # Merge source groups before restoring the old primary keys.
    op.execute('''CREATE TEMP TABLE analytics_daily_merge AS
        SELECT video_id, day, event, dimension, sum(count)::integer AS count, sum(visitors)::integer AS visitors
        FROM analytics_daily GROUP BY video_id, day, event, dimension''')
    op.execute('DELETE FROM analytics_daily')
    op.execute('''INSERT INTO analytics_daily (video_id, day, event, dimension, count, visitors)
        SELECT * FROM analytics_daily_merge''')
    op.execute('''DELETE FROM analytics_daily_visitors a USING analytics_daily_visitors b
        WHERE a.video_id=b.video_id AND a.day=b.day AND a.event=b.event
        AND a.dimension=b.dimension AND a.visitor_hash=b.visitor_hash AND a.source>b.source''')
    op.execute('''UPDATE analytics_daily d SET visitors = (
        SELECT count(*) FROM analytics_daily_visitors v WHERE v.video_id=d.video_id
        AND v.day=d.day AND v.event=d.event AND v.dimension=d.dimension)''')
    for table, keys in [('analytics_daily', ['video_id', 'day', 'event', 'dimension']),
                        ('analytics_daily_visitors', ['video_id', 'day', 'event', 'dimension', 'visitor_hash'])]:
        op.drop_constraint(table + '_pkey', table, type_='primary')
        op.drop_column(table, 'source')
        op.create_primary_key(table + '_pkey', table, keys)
    op.drop_index('ix_analytics_events_video_time_id', table_name='analytics_events')
    for name in ('snapshot', 'reason', 'task_id', 'claim_id', 'source'):
        op.drop_column('analytics_events', name)
    op.drop_column('skill_links', 'analytics_context')
