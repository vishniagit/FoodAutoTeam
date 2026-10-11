"""Independent v55 prototype; not an actual Alembic revision.

Future integration requires explicit frozen DDL, selected source lock proof and
full schema/restore verification. Never creates/deletes unrelated metadata.
"""
from sqlalchemy import text
from apps.api.finance_mapping_models import FinanceMappingBase

TABLES=('manual_finance_mapping_policies','manual_finance_mapping_configurations','manual_finance_mapping_decisions')


def upgrade(connection):
    FinanceMappingBase.metadata.create_all(connection,tables=[FinanceMappingBase.metadata.tables[name] for name in TABLES])


def downgrade(connection):
    if connection.dialect.name=='postgresql':connection.execute(text('LOCK TABLE '+','.join(TABLES)+' IN ACCESS EXCLUSIVE MODE'))
    elif connection.dialect.name=='sqlite':connection.execute(text('UPDATE manual_finance_mapping_policies SET id=id WHERE 0=1'))
    else:raise RuntimeError('Unsupported financial mapping prototype database')
    if any(connection.scalar(text('SELECT COUNT(*) FROM '+table)) for table in TABLES):raise RuntimeError('Saved manual mapping policies/facts prevent downgrade')
    FinanceMappingBase.metadata.drop_all(connection,tables=[FinanceMappingBase.metadata.tables[name] for name in TABLES])
    if connection.dialect.name=='postgresql':
        for name in ('guard_manual_finance_mapping_policy','guard_manual_finance_mapping_configurations','guard_manual_finance_mapping_decisions'):
            connection.execute(text('DROP FUNCTION '+name+'()'))
