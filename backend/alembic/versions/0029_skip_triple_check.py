from alembic import op
import sqlalchemy as sa

revision = '0029_skip_triple_check'
down_revision = '0028_resource_phrases'


def upgrade():
    op.add_column('video_tasks', sa.Column('skip_triple_check', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column('video_tasks', 'skip_triple_check')
