"""Add lights_path and mosaic_panel to observation_request_position

Revision ID: c3d8e5f1a2b6
Revises: 483dbf69f43a
Create Date: 2026-12-05 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3d8e5f1a2b6'
down_revision = '483dbf69f43a'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('observation_request_position', schema=None) as batch_op:
        batch_op.add_column(sa.Column('lights_path', sa.String(length=500), nullable=True))
        batch_op.add_column(sa.Column('mosaic_panel', sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table('observation_request_position', schema=None) as batch_op:
        batch_op.drop_column('mosaic_panel')
        batch_op.drop_column('lights_path')
