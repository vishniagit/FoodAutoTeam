"""Team-wide module visibility, enabled by default."""
from alembic import op
import sqlalchemy as sa

revision = 'n9cf375a28de'
down_revision = 'm8be264917cd'
branch_labels = depends_on = None


def upgrade():
    op.create_table('module_visibility',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('hidden_modules', sa.JSON(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.UniqueConstraint('tenant_id', name='uq_module_visibility_tenant'))
    op.create_index('ix_module_visibility_tenant_id', 'module_visibility', ['tenant_id'])


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('LOCK TABLE module_visibility IN ACCESS EXCLUSIVE MODE'))
    if connection.scalar(sa.text('SELECT COUNT(*) FROM module_visibility')):
        raise RuntimeError('Saved module settings require a verified backup to downgrade')
    op.drop_table('module_visibility')
