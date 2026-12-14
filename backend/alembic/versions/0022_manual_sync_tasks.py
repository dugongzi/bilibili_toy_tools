from alembic import op
import sqlalchemy as sa

revision = '0022_manual_sync_tasks'
down_revision = '0021_account_history_sync'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('manual_sync_tasks',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('space', sa.String(20), nullable=False),
        sa.Column('creator_id', sa.Uuid(), nullable=False),
        sa.Column('creator_uid', sa.String(32), nullable=False),
        sa.Column('creator_name', sa.String(200), nullable=False),
        sa.Column('owner_id', sa.Uuid()), sa.Column('owner_name', sa.String(120)),
        sa.Column('requested_by', sa.Uuid(), nullable=False),
        sa.Column('requested_by_name', sa.String(120), nullable=False),
        sa.Column('scope', sa.String(20), nullable=False),
        sa.Column('status', sa.String(20), nullable=False), sa.Column('run_id', sa.Uuid()),
        sa.Column('details', sa.JSON(), nullable=False), sa.Column('finished_at', sa.DateTime(timezone=True)))
    op.create_index('ix_manual_sync_tasks_run_id', 'manual_sync_tasks', ['run_id'])
    op.create_index('ix_manual_sync_tasks_status_created_at', 'manual_sync_tasks', ['status', 'created_at'])


def downgrade():
    op.drop_index('ix_manual_sync_tasks_status_created_at', table_name='manual_sync_tasks')
    op.drop_index('ix_manual_sync_tasks_run_id', table_name='manual_sync_tasks')
    op.drop_table('manual_sync_tasks')
