"""Add upstream creator profiles to both spaces."""
from alembic import op
import sqlalchemy as sa

revision = '0003_creator_profile'
down_revision = '0002_admin_owner'
branch_labels = None
depends_on = None


def upgrade():
    for table in ('work_creators', 'benchmark_creators'):
        op.add_column(table, sa.Column('avatar_url', sa.String(2048), nullable=False, server_default=''))
        op.add_column(table, sa.Column('signature', sa.Text(), nullable=False, server_default=''))
        op.add_column(table, sa.Column('archive_count', sa.BigInteger(), nullable=False, server_default='0'))
        op.add_column(table, sa.Column('total_likes', sa.BigInteger(), nullable=False, server_default='0'))
        op.add_column(table, sa.Column('official_role', sa.Integer(), nullable=False, server_default='0'))
        op.add_column(table, sa.Column('official_title', sa.Text(), nullable=False, server_default=''))
        op.add_column(table, sa.Column('official_description', sa.Text(), nullable=False, server_default=''))
        op.add_column(table, sa.Column('official_type', sa.Integer(), nullable=False, server_default='-1'))


def downgrade():
    for table in ('benchmark_creators', 'work_creators'):
        for column in ('official_type', 'official_description', 'official_title', 'official_role',
                       'total_likes', 'archive_count', 'signature', 'avatar_url'):
            op.drop_column(table, column)
