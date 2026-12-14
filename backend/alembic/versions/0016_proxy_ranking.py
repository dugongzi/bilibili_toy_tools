from alembic import op
import sqlalchemy as sa

revision = '0016_proxy_ranking'
down_revision = '0015_proxy_subscriptions'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('proxy_endpoints', sa.Column('rank_latency_ms', sa.Integer()))
    op.add_column('proxy_endpoints', sa.Column('usage_count', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('proxy_endpoints', sa.Column('consecutive_failures', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('proxy_endpoints', sa.Column('last_request_ms', sa.Integer()))
    op.add_column('proxy_endpoints', sa.Column('last_used_at', sa.DateTime(timezone=True)))
    op.add_column('proxy_subscriptions', sa.Column('progress_total', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('proxy_subscriptions', sa.Column('progress_done', sa.Integer(), nullable=False, server_default='0'))
    op.add_column('proxy_subscriptions', sa.Column('progress_failed', sa.Integer(), nullable=False, server_default='0'))
    op.execute('UPDATE proxy_endpoints SET rank_latency_ms = latency_ms WHERE latency_ms IS NOT NULL')


def downgrade():
    op.drop_column('proxy_subscriptions', 'progress_failed')
    op.drop_column('proxy_subscriptions', 'progress_done')
    op.drop_column('proxy_subscriptions', 'progress_total')
    op.drop_column('proxy_endpoints', 'last_used_at')
    op.drop_column('proxy_endpoints', 'last_request_ms')
    op.drop_column('proxy_endpoints', 'consecutive_failures')
    op.drop_column('proxy_endpoints', 'usage_count')
    op.drop_column('proxy_endpoints', 'rank_latency_ms')
