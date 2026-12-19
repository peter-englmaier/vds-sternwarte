"""Koordinaten in Grad und ihre Herkunft je Position

Neue Spalten ``ra_deg``, ``dec_deg`` (J2000, Grad) und ``coordinate_source``
(``user``/``openngc``) in ``observation_request_position``. Die alten Spalten
``target_coordinates``, ``target_coordinates_lock`` und ``ra_h`` … ``dec_s``
bleiben vorerst und werden in einem späteren Schritt entfernt.

Revision ID: 06f3491da47f
Revises: 7b4e2f9a1c35
Create Date: 2026-12-19 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '06f3491da47f'
down_revision = '7b4e2f9a1c35'
branch_labels = None
depends_on = None


def upgrade():
    """Add ra_deg, dec_deg and coordinate_source to the positions."""
    with op.batch_alter_table('observation_request_position', schema=None) as batch_op:
        batch_op.add_column(sa.Column('ra_deg', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('dec_deg', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('coordinate_source', sa.String(length=20), nullable=True))


def downgrade():
    """Remove ra_deg, dec_deg and coordinate_source again."""
    with op.batch_alter_table('observation_request_position', schema=None) as batch_op:
        batch_op.drop_column('coordinate_source')
        batch_op.drop_column('dec_deg')
        batch_op.drop_column('ra_deg')
