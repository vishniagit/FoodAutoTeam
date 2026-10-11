"""Future index-only template outside actual Alembic revisions; unregistered."""
from alembic import op

TABLES=('reviews','content_cards','ideas')

def upgrade():
    for table in TABLES:op.create_index('ix_'+table+'_tenant_created_id',table,['tenant_id','created_at','id'])

def downgrade():
    for table in reversed(TABLES):op.drop_index('ix_'+table+'_tenant_created_id',table_name=table)
