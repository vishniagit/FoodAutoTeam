import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


@pytest.mark.parametrize('used', ['quarantine', 'preferences', 'contract'])
def test_v09_migration_preserves_receipts_and_guards_loss(tmp_path, used):
    engine = create_engine('sqlite:///' + str(tmp_path / 'v09.db'))
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'a7cd7885aa9e')
        connection.execute(text("INSERT INTO receipts (id,tenant_id,order_id,remaining,received,defective,expires_on,lot,note,created_at,updated_at) VALUES ('old','demo','order',7,10,0,'2030-01-01','LOT','existing','2026-01-01','2026-01-01')"))
        command.upgrade(config, 'head')
        assert connection.execute(text("SELECT remaining, quarantined, version FROM receipts WHERE id='old'")).one() == (7, 0, 1)
        command.downgrade(config, 'a7cd7885aa9e')
        command.upgrade(config, 'head')
        if used == 'quarantine':
            connection.execute(text("UPDATE receipts SET quarantine_reason='Released after inspection' WHERE id='old'"))
            expected = 'Cannot downgrade quarantine decisions'
        elif used == 'preferences':
            connection.execute(text("INSERT INTO notification_preferences (id,tenant_id,subject,enabled,kinds,timezone,version,created_at,updated_at) VALUES ('p','demo','person',1,'[]','UTC',1,'2026-01-01','2026-01-01')"))
            expected = 'Cannot downgrade saved v09 records'
        else:
            connection.execute(text("INSERT INTO supplier_contracts (id,tenant_id,supplier_id,reference,title,terms,source_text,deviations,status,reason,signed_reference,history,version,created_at,updated_at) VALUES ('c','demo','supplier','REF','Contract','{}','Source text','[]','draft','','','[]',1,'2026-01-01','2026-01-01')"))
            expected = 'Cannot downgrade saved v09 records'
        with pytest.raises(RuntimeError, match=expected):
            command.downgrade(config, 'a7cd7885aa9e')
        assert connection.execute(text("SELECT remaining FROM receipts WHERE id='old'")).scalar() == 7
    engine.dispose()
