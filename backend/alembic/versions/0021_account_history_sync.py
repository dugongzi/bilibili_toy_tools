from alembic import op
import sqlalchemy as sa

revision = '0021_account_history_sync'
down_revision = '0020_auto_sync_cycles'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('work_creators', 'benchmark_creators'):
        op.add_column(table, sa.Column('history_sync_limit', sa.Integer(), nullable=True))
        op.create_check_constraint(f'ck_{table}_history_sync_limit', table,
                                   'history_sync_limit IS NULL OR history_sync_limit >= 0')


def downgrade():
    for table in ('work_creators', 'benchmark_creators'):
        op.drop_constraint(f'ck_{table}_history_sync_limit', table, type_='check')
        op.drop_column(table, 'history_sync_limit')
