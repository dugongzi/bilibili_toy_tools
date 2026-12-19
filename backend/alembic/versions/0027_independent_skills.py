"""Add standalone Skills without video dependencies."""
from alembic import op
import sqlalchemy as sa
revision = '0027_independent_skills'
down_revision = '0026_acquisition'
branch_labels = None
depends_on = None

def upgrade():
    op.create_table('standalone_skills',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('owner_id', sa.Uuid(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('token', sa.String(43), unique=True, nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('description', sa.String(2000), nullable=False),
        sa.Column('instruction', sa.Text(), nullable=False),
        sa.Column('expires_at', sa.BigInteger(), nullable=True),
        sa.Column('read_count', sa.BigInteger(), nullable=False, server_default='0'),
        sa.Column('last_read_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_standalone_skills_owner_id', 'standalone_skills', ['owner_id'])

def downgrade():
    op.drop_table('standalone_skills')
