"""Keep the declared conditions behind a supplier order without rewriting history."""
from alembic import op
import sqlalchemy as sa

revision = 'y1c5e7a9b3d4'
down_revision = 'x0b4d6f8a2c3'
branch_labels = depends_on = None


def upgrade():
    op.add_column('purchase_orders', sa.Column('conditions_basis', sa.JSON(), nullable=False, server_default='{}'))


def downgrade():
    connection = op.get_bind()
    rows = connection.execute(sa.text('SELECT conditions_basis FROM purchase_orders')).scalars()
    import json
    for value in rows:
        if isinstance(value, str): value = json.loads(value)
        if value:
            raise RuntimeError('Purchasing condition evidence must be preserved; downgrade refused')
    with op.batch_alter_table('purchase_orders') as batch:
        batch.drop_column('conditions_basis')
