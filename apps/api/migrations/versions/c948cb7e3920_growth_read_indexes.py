"""Additive bounded growth read keyset indexes."""
from alembic import op

revision='c948cb7e3920'
down_revision='c947ab6e2810'
branch_labels=None
depends_on=None

TABLES=('reviews','content_cards','ideas')

def upgrade():
    for table in TABLES:op.create_index('ix_'+table+'_tenant_created_id',table,['tenant_id','created_at','id'])

def downgrade():
    for table in reversed(TABLES):op.drop_index('ix_'+table+'_tenant_created_id',table_name=table)
