"""Indexes supporting tenant-scoped chronological keyset lists.

Revision ID: dbe14c7c2a10
Revises: f6425bd54394
"""
from alembic import op

revision='dbe14c7c2a10'
down_revision='f6425bd54394'
branch_labels=None
depends_on=None


def upgrade():
    for table in ('tasks','audit','notifications','skus'):
        op.create_index(f'ix_{table}_tenant_created_id',table,['tenant_id','created_at','id'])


def downgrade():
    # Dropping only secondary indexes preserves all business/evidence records.
    for table in reversed(('tasks','audit','notifications','skus')):
        op.drop_index(f'ix_{table}_tenant_created_id',table_name=table)
