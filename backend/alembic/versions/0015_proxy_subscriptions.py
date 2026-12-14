from alembic import op
import sqlalchemy as sa

revision = '0015_proxy_subscriptions'
down_revision = '0014_proxy_pool'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('proxy_endpoints', sa.Column('manual', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table('proxy_subscriptions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('encrypted_url', sa.Text(), nullable=False),
        sa.Column('url_fingerprint', sa.String(64), nullable=False, unique=True),
        sa.Column('display', sa.String(512), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('interval_minutes', sa.Integer(), nullable=False),
        sa.Column('next_update', sa.DateTime(timezone=True)),
        sa.Column('last_update', sa.DateTime(timezone=True)),
        sa.Column('last_result', sa.String(200), nullable=False),
        sa.Column('lease_id', sa.Uuid()),
        sa.Column('lease_until', sa.DateTime(timezone=True)),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('interval_minutes >= 5 AND interval_minutes <= 10080'))
    op.create_table('proxy_subscription_endpoints',
        sa.Column('subscription_id', sa.Uuid(), sa.ForeignKey('proxy_subscriptions.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('endpoint_id', sa.Uuid(), sa.ForeignKey('proxy_endpoints.id', ondelete='CASCADE'), primary_key=True))


def downgrade():
    op.drop_table('proxy_subscription_endpoints')
    op.drop_table('proxy_subscriptions')
    op.drop_column('proxy_endpoints', 'manual')
