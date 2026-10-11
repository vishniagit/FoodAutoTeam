"""Isolated v58 schema preparation only; NOT an actual Alembic revision.

Actual GO must replace with explicit frozen DDL/native/populated downgrade proof.
"""
from sqlalchemy import text
from apps.api.personal_delivery_models import PersonalDeliveryBase

TABLES=('personal_delivery_policies','personal_deliveries','personal_delivery_events')
def upgrade(connection):
    PersonalDeliveryBase.metadata.create_all(connection,tables=[PersonalDeliveryBase.metadata.tables[name] for name in TABLES])
def downgrade(connection):
    if connection.dialect.name=='postgresql':connection.execute(text('LOCK TABLE '+','.join(TABLES)+' IN ACCESS EXCLUSIVE MODE'))
    elif connection.dialect.name=='sqlite':connection.execute(text('UPDATE personal_delivery_policies SET id=id WHERE 0=1'))
    else:raise RuntimeError('Unsupported personal delivery database')
    if any(connection.scalar(text('SELECT COUNT(*) FROM '+table)) for table in TABLES):raise RuntimeError('Personal policies/messages/evidence prevent downgrade')
    PersonalDeliveryBase.metadata.drop_all(connection,tables=[PersonalDeliveryBase.metadata.tables[name] for name in TABLES])
    if connection.dialect.name=='postgresql':connection.execute(text('DROP FUNCTION guard_personal_delivery_event()'))
