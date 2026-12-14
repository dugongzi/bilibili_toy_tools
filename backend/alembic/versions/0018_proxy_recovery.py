from alembic import op
import sqlalchemy as sa

revision = '0018_proxy_recovery'
down_revision = '0017_proxy_error_details'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('proxy_config', sa.Column('next_recovery', sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column('proxy_config', 'next_recovery')
