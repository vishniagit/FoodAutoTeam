"""T24: saved views of read-only system sources (filters, sorting, grouping), personal to their owner.

System sources (`system:<key>`) are not rows of ai_tables, so ai_table_views cannot reference them.
Template tables and refreshing sources keep their settings in ai_tables.binding (JSON) and need no schema change.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 't24a1b2c3d4e'
down_revision = 'i23a1b2c3d4e'
branch_labels = depends_on = None


def j(name):
    return sa.Column(name, sa.JSON().with_variant(postgresql.JSONB(), 'postgresql'), nullable=False)


def upgrade():
    op.create_table('ai_table_source_views',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('tenant_id', sa.String(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('source', sa.String(length=64), nullable=False),
        sa.Column('owner', sa.String(length=200), nullable=False),
        sa.Column('name', sa.String(length=200), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        j('filters'), j('sorts'),
        sa.Column('group_by', sa.String(length=64), nullable=True),
        j('hidden_columns'), j('column_widths'), j('layout'),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.CheckConstraint("kind IN ('grid','kanban','gallery','chart')", name='ck_ai_source_view_kind'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ai_table_source_views_tenant_id', 'ai_table_source_views', ['tenant_id'])
    op.create_index('ix_ai_source_views_owner', 'ai_table_source_views', ['tenant_id', 'source', 'owner'])


def downgrade():
    op.drop_index('ix_ai_source_views_owner', table_name='ai_table_source_views')
    op.drop_index('ix_ai_table_source_views_tenant_id', table_name='ai_table_source_views')
    op.drop_table('ai_table_source_views')
