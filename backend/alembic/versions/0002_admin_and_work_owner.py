"""Add administrator role and enforce work creator ownership."""
from alembic import op
import sqlalchemy as sa

revision = '0002_admin_owner'
down_revision = '0001_core'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('users', sa.Column('is_admin', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_unique_constraint('uq_work_creators_id_user_id', 'work_creators', ['id', 'user_id'])
    op.create_foreign_key(
        'fk_work_videos_creator_owner', 'work_videos', 'work_creators',
        ['creator_id', 'user_id'], ['id', 'user_id'], ondelete='CASCADE',
    )
    email = op.get_context().config.attributes.get('admin_email')
    if email:
        op.execute(sa.text("UPDATE users SET is_admin = TRUE WHERE lower(email) = lower(:email)").bindparams(email=email.strip().casefold()))


def downgrade():
    op.drop_constraint('fk_work_videos_creator_owner', 'work_videos', type_='foreignkey')
    op.drop_constraint('uq_work_creators_id_user_id', 'work_creators', type_='unique')
    op.drop_column('users', 'is_admin')
