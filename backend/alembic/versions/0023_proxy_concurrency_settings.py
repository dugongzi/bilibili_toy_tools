from alembic import op
import sqlalchemy as sa


revision = '0023_proxy_concurrency_settings'
down_revision = '0022_manual_sync_tasks'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('proxy_config', sa.Column('proxy_parallel', sa.Integer(), server_default='3', nullable=False))
    op.add_column('proxy_config', sa.Column('proxy_global_slots', sa.Integer(), server_default='12', nullable=False))
    op.add_column('proxy_config', sa.Column('yt_dlp_workers', sa.Integer(), server_default='3', nullable=False))
    op.add_column('proxy_config', sa.Column('measurement_concurrency', sa.Integer(), server_default='20', nullable=False))
    op.create_check_constraint('ck_proxy_config_proxy_parallel', 'proxy_config', 'proxy_parallel >= 1')
    op.create_check_constraint('ck_proxy_config_proxy_global_slots', 'proxy_config', 'proxy_global_slots >= 1')
    op.create_check_constraint('ck_proxy_config_yt_dlp_workers', 'proxy_config', 'yt_dlp_workers >= 1')
    op.create_check_constraint('ck_proxy_config_measurement_concurrency', 'proxy_config', 'measurement_concurrency >= 1')


def downgrade():
    op.drop_constraint('ck_proxy_config_measurement_concurrency', 'proxy_config', type_='check')
    op.drop_constraint('ck_proxy_config_yt_dlp_workers', 'proxy_config', type_='check')
    op.drop_constraint('ck_proxy_config_proxy_global_slots', 'proxy_config', type_='check')
    op.drop_constraint('ck_proxy_config_proxy_parallel', 'proxy_config', type_='check')
    op.drop_column('proxy_config', 'measurement_concurrency')
    op.drop_column('proxy_config', 'yt_dlp_workers')
    op.drop_column('proxy_config', 'proxy_global_slots')
    op.drop_column('proxy_config', 'proxy_parallel')
