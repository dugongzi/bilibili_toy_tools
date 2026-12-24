"""Store share phrases and encrypted resource destinations."""
from alembic import op
import sqlalchemy as sa

revision = '0028_resource_phrases'
down_revision = '0027_independent_skills'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('resource_phrases',
        sa.Column('code', sa.String(24), primary_key=True),
        sa.Column('video_id', sa.Uuid(), sa.ForeignKey('work_videos.id', ondelete='CASCADE'), nullable=False, unique=True),
        sa.Column('encrypted_url', sa.Text(), nullable=False))


def downgrade():
    op.drop_table('resource_phrases')
