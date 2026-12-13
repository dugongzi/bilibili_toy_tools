"""Add per-user Qwen promotion configuration."""
from alembic import op
import sqlalchemy as sa

revision = '0006_qwen_config'
down_revision = '0005_resource_categories'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'qwen_configs',
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('config', sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column('version', sa.Integer(), nullable=False, server_default=sa.text('1')),
    )


def downgrade():
    op.drop_table('qwen_configs')
