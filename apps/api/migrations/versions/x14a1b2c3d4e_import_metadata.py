"""X14 import templates, masked mapping contexts and dictionary metadata."""
from alembic import op
import sqlalchemy as sa

revision = 'x14a1b2c3d4e'
down_revision = 'e13a1b2c3d4e'
branch_labels = depends_on = None


def common():
    return [sa.Column('id', sa.String(), primary_key=True),
            sa.Column('tenant_id', sa.String(), nullable=False, index=True),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False)]


def upgrade():
    op.create_table('import_templates', *common(),
        sa.Column('target', sa.String(30), nullable=False),
        sa.Column('name', sa.String(160), nullable=False),
        sa.Column('header_signature', sa.JSON(), nullable=False),
        sa.Column('mapping', sa.JSON(), nullable=False),
        sa.Column('transforms', sa.JSON(), nullable=False),
        sa.Column('created_by', sa.String(200), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('archived', sa.Boolean(), nullable=False))
    op.create_table('import_mapping_contexts', *common(),
        sa.Column('target', sa.String(30), nullable=False),
        sa.Column('created_by', sa.String(200), nullable=False),
        sa.Column('facts', sa.JSON(), nullable=False))
    op.create_table('dictionary_entries', *common(),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('key', sa.String(200), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('position', sa.Integer(), nullable=False),
        sa.Column('archived', sa.Boolean(), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.UniqueConstraint('tenant_id', 'kind', 'key'))


def downgrade():
    for name in ('dictionary_entries', 'import_mapping_contexts', 'import_templates'):
        op.drop_table(name)
