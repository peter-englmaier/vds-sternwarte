"""Reservation date unique per observatory instead of globally (#244)

Revision ID: 7b4e2f9a1c35
Revises: c3d8e5f1a2b6
Create Date: 2026-12-17 12:00:00.000000

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = '7b4e2f9a1c35'
down_revision = 'c3d8e5f1a2b6'
branch_labels = None
depends_on = None


def upgrade():
    """Replace the unique date by a unique (observatory_id, date)."""
    with op.batch_alter_table('observatory_reservation', schema=None) as batch_op:
        batch_op.drop_constraint('uq_observatory_reservation_date', type_='unique')
        batch_op.create_unique_constraint('uq_observatory_reservation_observatory_id_date', ['observatory_id', 'date'])


def downgrade():
    """Restore the globally unique date; fails if a night is reserved at several observatories."""
    with op.batch_alter_table('observatory_reservation', schema=None) as batch_op:
        batch_op.drop_constraint('uq_observatory_reservation_observatory_id_date', type_='unique')
        batch_op.create_unique_constraint('uq_observatory_reservation_date', ['date'])
