"""Compatibility preparation entrypoint: explicit two-table DDL only."""
from alembic import op
from .sku_launch_explicit import install,remove,tables,guards

def upgrade():
    tables(op);guards(op.get_bind())

def downgrade():remove(op.get_bind(),op)
