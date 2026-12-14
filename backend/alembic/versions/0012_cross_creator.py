from alembic import op
import sqlalchemy as sa

revision = '0012_cross_creator'
down_revision = '0011_creator_toy_url'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('recommendation_schemes', sa.Column(
        'allow_cross_creator', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column('recommendation_schemes', 'allow_cross_creator')
