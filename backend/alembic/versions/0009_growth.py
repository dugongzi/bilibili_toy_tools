from alembic import op
import sqlalchemy as sa

revision = '0009_growth'
down_revision = '0008_resource_entries'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('skill_links', sa.Column('analytics_allowed', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('skill_links', 'analytics_allowed', server_default=None)
    op.create_table('analytics_events',
        sa.Column('event_id', sa.Uuid(), primary_key=True),
        sa.Column('video_id', sa.Uuid(), sa.ForeignKey('work_videos.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event', sa.String(40), nullable=False),
        sa.Column('visitor_hash', sa.String(64), nullable=False),
        sa.Column('device', sa.String(10), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('scheme_id', sa.Uuid(), nullable=True),
        sa.Column('placement', sa.String(10), nullable=True),
        sa.Column('recommendation_token', sa.String(64), nullable=True))
    op.create_index('ix_analytics_events_video_id', 'analytics_events', ['video_id'])
    op.create_index('ix_analytics_events_created_at', 'analytics_events', ['created_at'])
    op.create_table('triple_credits',
        sa.Column('creator_id', sa.Uuid(), sa.ForeignKey('work_creators.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('identity_hash', sa.String(64), primary_key=True),
        sa.Column('video_id', sa.Uuid(), sa.ForeignKey('work_videos.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False))
    op.create_table('recommendation_schemes',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('creator_ids', sa.JSON(), nullable=False),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('rules', sa.JSON(), nullable=False))
    op.create_index('ix_recommendation_schemes_user_id', 'recommendation_schemes', ['user_id'])


def downgrade():
    op.drop_column('skill_links', 'analytics_allowed')
    op.drop_table('recommendation_schemes')
    op.drop_table('triple_credits')
    op.drop_table('analytics_events')
