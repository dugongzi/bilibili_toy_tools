from alembic import op
import sqlalchemy as sa

revision = '0017_proxy_error_details'
down_revision = '0016_proxy_ranking'
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column('proxy_endpoints', 'error', existing_type=sa.String(100), type_=sa.Text(), existing_nullable=False)


def downgrade():
    op.alter_column('proxy_endpoints', 'error', existing_type=sa.Text(), type_=sa.String(100),
                    existing_nullable=False, postgresql_using='left(error, 100)')
