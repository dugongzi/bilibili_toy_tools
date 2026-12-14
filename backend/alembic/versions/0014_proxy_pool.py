from alembic import op
import sqlalchemy as sa

revision = '0014_proxy_pool'
down_revision = '0013_matrix_groups'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('proxy_config',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('scheduled', sa.Boolean(), nullable=False),
        sa.Column('interval_minutes', sa.Integer(), nullable=False),
        sa.Column('next_check', sa.DateTime(timezone=True)),
        sa.Column('last_route', sa.String(20), nullable=False, server_default=''),
        sa.Column('last_route_at', sa.DateTime(timezone=True)),
        sa.CheckConstraint('id = 1'),
        sa.CheckConstraint('interval_minutes >= 5 AND interval_minutes <= 1440'))
    op.create_table('proxy_endpoints',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('fingerprint', sa.String(64), nullable=False, unique=True),
        sa.Column('encrypted_url', sa.Text(), nullable=False),
        sa.Column('display', sa.String(512), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('latency_ms', sa.Integer()),
        sa.Column('checked_at', sa.DateTime(timezone=True)),
        sa.Column('error', sa.String(100), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table('proxy_endpoints')
    op.drop_table('proxy_config')
