"""F1b: component products and reviewable fulfillment decisions."""
from alembic import op
import sqlalchemy as sa

revision = 'f1b1526a1121'
down_revision = 'f1c1526a1120'
branch_labels = depends_on = None


def upgrade():
    op.add_column('skus', sa.Column('is_component', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table('fulfillment_decisions',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False, index=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('kind', sa.String(20), nullable=False),
        sa.Column('code', sa.String(64), nullable=False),
        sa.Column('name', sa.String(500), nullable=False),
        sa.Column('confidence', sa.String(20), nullable=False),
        sa.Column('status', sa.String(30), nullable=False),
        sa.Column('explanation', sa.String(4000), nullable=False),
        sa.Column('source', sa.String(2000), nullable=False),
        sa.Column('proposal', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('decided_by', sa.String(200)),
        sa.UniqueConstraint('tenant_id', 'kind', 'code', name='uq_ff_decision'))


def downgrade():
    db = op.get_bind()
    if db.scalar(sa.text('SELECT count(*) FROM fulfillment_decisions')) or db.scalar(sa.text('SELECT count(*) FROM skus WHERE is_component')):
        raise RuntimeError('Cannot discard fulfillment decisions or component products')
    op.drop_table('fulfillment_decisions')
    op.drop_column('skus', 'is_component')
