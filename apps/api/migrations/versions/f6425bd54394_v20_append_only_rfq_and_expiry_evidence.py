"""Append-only guards for recorded v20 evidence; no data rewriting."""
from alembic import op
import sqlalchemy as sa
revision='f6425bd54394'
down_revision='1b67035b53d0'
branch_labels=None
depends_on=None
TABLES=('rfq_events','quality_expiry_milestones')


def upgrade():
    connection=op.get_bind()
    if connection.dialect.name=='sqlite':
        for name in TABLES:
            for verb in ('UPDATE','DELETE'):
                connection.execute(sa.text(f"CREATE TRIGGER {name}_no_{verb.lower()} BEFORE {verb} ON {name} BEGIN SELECT RAISE(ABORT, 'v20 evidence is append-only'); END"))
    else:
        connection.execute(sa.text("CREATE FUNCTION reject_v20_evidence_mutation() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'v20 evidence is append-only'; END $$"))
        for name in TABLES:
            connection.execute(sa.text(f'CREATE TRIGGER {name}_immutable BEFORE UPDATE OR DELETE ON {name} FOR EACH ROW EXECUTE FUNCTION reject_v20_evidence_mutation()'))


def downgrade():
    connection=op.get_bind()
    for name in ('rfq_requests','rfq_events','quality_expiry_policies','quality_expiry_milestones'):
        if connection.scalar(sa.text(f'SELECT COUNT(*) FROM {name}')):
            raise RuntimeError('Cannot downgrade saved v20 records; restore a verified backup')
    if connection.dialect.name=='sqlite':
        for name in TABLES:
            for verb in ('update','delete'):
                connection.execute(sa.text(f'DROP TRIGGER {name}_no_{verb}'))
    else:
        for name in TABLES:
            connection.execute(sa.text(f'DROP TRIGGER {name}_immutable ON {name}'))
        connection.execute(sa.text('DROP FUNCTION reject_v20_evidence_mutation()'))
