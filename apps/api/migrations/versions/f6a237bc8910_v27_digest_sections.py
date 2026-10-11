"""v27 optional immutable digest sections; preserve legacy NULL evidence."""
from alembic import op
import sqlalchemy as sa

revision = 'f6a237bc8910'
down_revision = 'c871df3e90a2'
branch_labels = None
depends_on = None


def upgrade():
    # Direct ADD avoids SQLite batch table replacement and preserves append-only triggers.
    op.add_column('digest_deliveries', sa.Column('sections', sa.JSON(none_as_null=True), nullable=True))


def downgrade():
    connection = op.get_bind()
    # Serialize with inserts before checking evidence, not after the check.
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('LOCK TABLE digest_deliveries IN ACCESS EXCLUSIVE MODE'))
    else:
        # Opens the SQLite write transaction without touching a row or firing guards.
        connection.execute(sa.text('UPDATE digest_deliveries SET id=id WHERE 0=1'))
    # SQL NULL alone means no persisted sections. JSON null/empty objects are evidence.
    if connection.scalar(sa.text('SELECT COUNT(*) FROM digest_deliveries WHERE sections IS NOT NULL')):
        raise RuntimeError('Cannot downgrade saved v27 sections; restore a verified backup')
    # SQLite >=3.35 supports direct DROP COLUMN without replacing table/guards.
    op.drop_column('digest_deliveries', 'sections')
