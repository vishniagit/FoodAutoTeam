"""Company article catalog and versioned monthly attachments."""
from alembic import op
import sqlalchemy as sa
revision='l7ad153806bc'
down_revision='k6fc042795ab'
branch_labels=depends_on=None


def common():
    return [sa.Column('id',sa.String(),primary_key=True),sa.Column('tenant_id',sa.String(),nullable=False),sa.Column('created_at',sa.DateTime(timezone=True),nullable=False),sa.Column('updated_at',sa.DateTime(timezone=True),nullable=False)]


def upgrade():
    op.create_table('pnl_articles',*common(),sa.Column('name',sa.String(160),nullable=False),sa.Column('parent_code',sa.String(60),nullable=False),sa.Column('active',sa.Boolean(),nullable=False),sa.Column('version',sa.Integer(),nullable=False))
    op.create_table('pnl_custom_lines',*common(),sa.Column('month_id',sa.String(),nullable=False),sa.Column('article_id',sa.String(),nullable=False),sa.Column('definition',sa.JSON(),nullable=False),sa.Column('effect',sa.String(20),nullable=False),sa.Column('position',sa.Integer(),nullable=False),sa.Column('amount',sa.Numeric(18,2),nullable=True),sa.Column('source_note',sa.String(1000),nullable=False),sa.Column('verified',sa.Boolean(),nullable=False),sa.Column('source_proof',sa.String(64),nullable=True),sa.Column('active',sa.Boolean(),nullable=False),sa.Column('created_by',sa.String(200),nullable=False),sa.UniqueConstraint('tenant_id','month_id','article_id',name='uq_pnl_custom_article'))
    for table in ('pnl_articles','pnl_custom_lines'):op.create_index('ix_'+table+'_tenant_id',table,['tenant_id'])


def downgrade():
    conn=op.get_bind()
    if conn.dialect.name=='postgresql':conn.execute(sa.text('LOCK TABLE pnl_articles,pnl_custom_lines IN ACCESS EXCLUSIVE MODE'))
    if any(conn.scalar(sa.text('SELECT COUNT(*) FROM '+t)) for t in ('pnl_articles','pnl_custom_lines')):raise RuntimeError('Saved articles require a verified backup to downgrade')
    op.drop_table('pnl_custom_lines');op.drop_table('pnl_articles')
