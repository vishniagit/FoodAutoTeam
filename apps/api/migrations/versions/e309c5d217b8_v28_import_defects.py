"""v28 explicit import defect queue and append-only operator decisions."""
from alembic import op
import sqlalchemy as sa
revision = 'e309c5d217b8'
down_revision = 'f6a237bc8910'
branch_labels = None
depends_on = None
TABLES = ('import_defects', 'import_defect_decisions')


def upgrade():
    op.create_table('import_defects',
    sa.Column('fingerprint', sa.String(length=64), nullable=False),
    sa.Column('source_sha256', sa.String(length=64), nullable=False),
    sa.Column('config_hash', sa.String(length=64), nullable=False),
    sa.Column('catalog_hash', sa.String(length=64), nullable=False),
    sa.Column('row_number', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('details', sa.JSON(), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('owner_role', sa.String(length=40), nullable=False),
    sa.Column('assignee_id', sa.String(), nullable=True),
    sa.Column('task_id', sa.String(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'fingerprint', name='uq_import_defect_fingerprint')
    )
    op.create_index('ix_import_defects_tenant_created_id', 'import_defects', ['tenant_id', 'created_at', 'id'], unique=False)
    op.create_index(op.f('ix_import_defects_tenant_id'), 'import_defects', ['tenant_id'], unique=False)
    op.create_table('import_defect_decisions',
    sa.Column('id', sa.String(), nullable=False),
    sa.Column('tenant_id', sa.String(), nullable=False),
    sa.Column('defect_id', sa.String(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('action', sa.String(length=20), nullable=False),
    sa.Column('from_status', sa.String(length=20), nullable=True),
    sa.Column('to_status', sa.String(length=20), nullable=False),
    sa.Column('owner_role', sa.String(length=40), nullable=False),
    sa.Column('assignee_id', sa.String(), nullable=True),
    sa.Column('reason', sa.String(length=1000), nullable=False),
    sa.Column('actor', sa.String(length=200), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('tenant_id', 'defect_id', 'version', name='uq_import_defect_decision_version')
    )
    op.create_index(op.f('ix_import_defect_decisions_defect_id'), 'import_defect_decisions', ['defect_id'], unique=False)
    op.create_index(op.f('ix_import_defect_decisions_tenant_id'), 'import_defect_decisions', ['tenant_id'], unique=False)

    connection = op.get_bind()
    if connection.dialect.name == 'sqlite':
        for verb in ('UPDATE', 'DELETE'):
            connection.execute(sa.text(f"CREATE TRIGGER import_defect_decisions_no_{verb.lower()} BEFORE {verb} ON import_defect_decisions BEGIN SELECT RAISE(ABORT, 'import defect decisions are append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_import_defect_decision_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'import defect decisions are append-only'; END $$"))
        connection.execute(sa.text('CREATE TRIGGER import_defect_decisions_immutable BEFORE UPDATE OR DELETE ON import_defect_decisions FOR EACH ROW EXECUTE FUNCTION reject_import_defect_decision_mutation()'))


def downgrade():
    connection = op.get_bind()
    if connection.dialect.name == 'postgresql':
        connection.execute(sa.text('LOCK TABLE import_defects, import_defect_decisions IN ACCESS EXCLUSIVE MODE'))
    else:
        connection.execute(sa.text('UPDATE import_defects SET id=id WHERE 0=1'))
    for name in TABLES:
        if connection.scalar(sa.text(f'SELECT COUNT(*) FROM {name}')):
            raise RuntimeError('Cannot downgrade saved v28 records; restore a verified backup')
    if connection.dialect.name == 'sqlite':
        for verb in ('update','delete'):
            connection.execute(sa.text(f'DROP TRIGGER import_defect_decisions_no_{verb}'))
    else:
        connection.execute(sa.text('DROP TRIGGER import_defect_decisions_immutable ON import_defect_decisions'))
        connection.execute(sa.text('DROP FUNCTION reject_import_defect_decision_mutation()'))
    for name in reversed(TABLES):
        op.drop_table(name)
