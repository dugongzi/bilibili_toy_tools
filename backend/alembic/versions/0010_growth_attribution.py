from alembic import op
import sqlalchemy as sa

revision = '0010_growth_attribution'
down_revision = '0009_growth'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('analytics_events', sa.Column('rule', sa.String(20), nullable=True))
    op.create_table('recommendation_batches',
        sa.Column('token', sa.String(64), primary_key=True),
        sa.Column('creator_id', sa.Uuid(), sa.ForeignKey('work_creators.id', ondelete='CASCADE'), nullable=False),
        sa.Column('scheme_id', sa.Uuid(), nullable=False),
        sa.Column('placement', sa.String(10), nullable=False),
        sa.Column('candidates', sa.JSON(), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_recommendation_batches_expires_at', 'recommendation_batches', ['expires_at'])
    op.create_table('analytics_daily',
        sa.Column('video_id', sa.Uuid(), sa.ForeignKey('work_videos.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('day', sa.String(10), primary_key=True),
        sa.Column('event', sa.String(40), primary_key=True),
        sa.Column('dimension', sa.String(100), primary_key=True),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('visitors', sa.Integer(), nullable=False))
    op.create_table('analytics_daily_visitors',
        sa.Column('video_id', sa.Uuid(), sa.ForeignKey('work_videos.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('day', sa.String(10), primary_key=True),
        sa.Column('event', sa.String(40), primary_key=True),
        sa.Column('dimension', sa.String(100), primary_key=True),
        sa.Column('visitor_hash', sa.String(64), primary_key=True))
    op.create_table('analytics_maintenance',
        sa.Column('name', sa.String(30), primary_key=True),
        sa.Column('next_run', sa.DateTime(timezone=True), nullable=False))
    op.execute("""INSERT INTO analytics_daily (video_id, day, event, dimension, count, visitors)
        SELECT video_id, to_char(created_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD'), event, '',
               count(*), count(DISTINCT NULLIF(visitor_hash, ''))
        FROM analytics_events GROUP BY 1, 2, 3""")
    op.execute("""INSERT INTO analytics_daily_visitors (video_id, day, event, dimension, visitor_hash)
        SELECT DISTINCT video_id, to_char(created_at AT TIME ZONE 'Asia/Shanghai', 'YYYY-MM-DD'), event, '', visitor_hash
        FROM analytics_events WHERE visitor_hash <> ''""")


def downgrade():
    op.drop_table('analytics_maintenance')
    op.drop_table('analytics_daily_visitors')
    op.drop_table('analytics_daily')
    op.drop_table('recommendation_batches')
    op.drop_column('analytics_events', 'rule')
