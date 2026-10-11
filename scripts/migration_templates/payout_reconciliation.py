"""Standalone v52 schema prototype, NOT an applied Alembic revision.

Actual integration must replace metadata creation with reviewed frozen explicit
DDL, assign a real parent revision and add populated downgrade proof.
"""
from sqlalchemy import text
from apps.api.payout_reconciliation_models import PayoutBase


TABLES=('expected_payouts','bank_receipts','payout_reconciliation_events')


def upgrade(connection):
    PayoutBase.metadata.create_all(connection,tables=[PayoutBase.metadata.tables[name] for name in TABLES])


def downgrade(connection):
    if connection.dialect.name=='postgresql':
        connection.execute(text('LOCK TABLE expected_payouts,bank_receipts,payout_reconciliation_events IN ACCESS EXCLUSIVE MODE'))
    elif connection.dialect.name=='sqlite':
        connection.execute(text('UPDATE expected_payouts SET id=id WHERE 0=1'))
    else:raise RuntimeError('Unsupported payout prototype database')
    if any(connection.scalar(text('SELECT COUNT(*) FROM '+table)) for table in TABLES):
        raise RuntimeError('Saved payout sources or reconciliation facts prevent downgrade')
    PayoutBase.metadata.drop_all(connection,tables=[PayoutBase.metadata.tables[name] for name in TABLES])
    if connection.dialect.name=='postgresql':
        for name in ('guard_expected_payouts','guard_bank_receipts','guard_payout_reconciliation_event'):
            connection.execute(text('DROP FUNCTION '+name+'()'))
