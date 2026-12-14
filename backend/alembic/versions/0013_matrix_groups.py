from alembic import op
import sqlalchemy as sa

revision = '0013_matrix_groups'
down_revision = '0012_cross_creator'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('matrix_groups',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('tasks', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_matrix_groups_user_id', 'matrix_groups', ['user_id'])
    op.add_column('work_videos', sa.Column('matrix_group_id', sa.Uuid(), sa.ForeignKey('matrix_groups.id', ondelete='SET NULL')))
    op.add_column('work_videos', sa.Column('original_tasks', sa.JSON()))
    op.create_index('ix_work_videos_matrix_group_id', 'work_videos', ['matrix_group_id'])


def downgrade():
    op.drop_column('work_videos', 'original_tasks')
    op.drop_index('ix_work_videos_matrix_group_id', table_name='work_videos')
    op.drop_column('work_videos', 'matrix_group_id')
    op.drop_table('matrix_groups')
