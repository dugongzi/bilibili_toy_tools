from alembic import op
import sqlalchemy as sa

revision = '0020_auto_sync_cycles'
down_revision = '0019_auto_sync'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('auto_sync_cycles',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True)))
    op.create_table('auto_sync_tasks',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cycle_id', sa.Uuid(), sa.ForeignKey('auto_sync_cycles.id', ondelete='CASCADE'), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('space', sa.String(20), nullable=False),
        sa.Column('creator_id', sa.Uuid(), nullable=False),
        sa.Column('creator_uid', sa.String(32), nullable=False),
        sa.Column('creator_name', sa.String(200), nullable=False),
        sa.Column('owner_id', sa.Uuid()), sa.Column('owner_name', sa.String(120)),
        sa.Column('status', sa.String(20), nullable=False), sa.Column('run_id', sa.Uuid()),
        sa.Column('details', sa.JSON(), nullable=False), sa.Column('finished_at', sa.DateTime(timezone=True)),
        sa.UniqueConstraint('cycle_id', 'position'))
    op.create_index('ix_auto_sync_tasks_cycle_id', 'auto_sync_tasks', ['cycle_id'])
    op.create_index('ix_auto_sync_tasks_run_id', 'auto_sync_tasks', ['run_id'])


def downgrade():
    op.drop_index('ix_auto_sync_tasks_run_id', table_name='auto_sync_tasks')
    op.drop_index('ix_auto_sync_tasks_cycle_id', table_name='auto_sync_tasks')
    op.drop_table('auto_sync_tasks')
    op.drop_table('auto_sync_cycles')
