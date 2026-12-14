from alembic import op
import sqlalchemy as sa

revision = '0011_creator_toy_url'
down_revision = '0010_growth_attribution'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('work_creators', sa.Column('toy_url', sa.String(2048), nullable=True))


def downgrade():
    op.drop_column('work_creators', 'toy_url')
