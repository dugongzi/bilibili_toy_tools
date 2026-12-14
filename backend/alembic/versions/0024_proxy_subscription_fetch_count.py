from alembic import op
import sqlalchemy as sa


revision = '0024_proxy_sub_count'
down_revision = '0023_proxy_concurrency_settings'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('proxy_config', sa.Column('subscription_fetch_count', sa.Integer(), server_default='20', nullable=False))
    op.create_check_constraint(
        'ck_proxy_config_subscription_fetch_count',
        'proxy_config',
        'subscription_fetch_count >= 1 AND subscription_fetch_count <= 20',
    )


def downgrade():
    op.drop_constraint('ck_proxy_config_subscription_fetch_count', 'proxy_config', type_='check')
    op.drop_column('proxy_config', 'subscription_fetch_count')
