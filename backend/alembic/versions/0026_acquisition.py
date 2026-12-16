from alembic import op
import sqlalchemy as sa

revision = '0026_acquisition'
down_revision = '0025_analytics_context'
branch_labels = depends_on = None


def upgrade():
    op.create_table('acquisition_daily',
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('day', sa.Date(), primary_key=True),
        sa.Column('code', sa.String(100), primary_key=True),
        sa.Column('count', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))


def downgrade():
    op.drop_table('acquisition_daily')
