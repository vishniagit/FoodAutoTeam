from datetime import timedelta
import pytest
from sqlalchemy import select, create_engine, text
from alembic import command
from alembic.config import Config
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import SKU, now
from apps.api.services.marketplace_reports import today
from apps.api.security import actor
from apps.api.workspace_models import Receipt, InventoryIssue
from test_api import client, login
from test_workspace import supplier, sku
from apps.api.services.event_worker import operations_tick


@pytest.mark.parametrize('role', ['designer', 'viewer', 'marketplace_manager'])
def test_inventory_permissions(client, role):
    login(client, role)
    assert client.get('/v3/supply/procurement/inventory/lots').status_code == 403
    assert client.get('/v3/supply/procurement/inventory/issues').status_code == 403
    assert client.post('/v3/supply/procurement/inventory/issues', json={'reference': 'TEST', 'sku_id': 'foreign', 'quantity': 1, 'purpose': 'Test'}).status_code == 403


def test_migration_preserves_old_receipt_and_blocks_lossy_downgrade(tmp_path):
    engine = create_engine('sqlite:///'+str(tmp_path/'migration.db'))
    config = Config('alembic.ini')
    with engine.begin() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, '37993700213a')
        connection.execute(text("INSERT INTO receipts (id, tenant_id, order_id, received, defective, expires_on, lot, note, created_at, updated_at) VALUES ('old','demo','order',10,2,'2030-01-01','old-lot','','2026-01-01','2026-01-01')"))
        command.upgrade(config, 'head')
        assert connection.execute(text("SELECT remaining FROM receipts WHERE id='old'")).scalar() == 8
        # Multiple acts now coexist; downgrade must refuse before deleting data.
        connection.execute(text("INSERT INTO receipts (id, tenant_id, order_id, received, defective, remaining, expires_on, lot, note, created_at, updated_at) VALUES ('new','demo','order',5,0,5,'2030-01-01','new-lot','','2026-01-01','2026-01-01')"))
        with pytest.raises(RuntimeError, match='Cannot downgrade used inventory'):
            command.downgrade(config, '37993700213a')
        assert connection.execute(text('SELECT SUM(remaining) FROM receipts')).scalar() == 13
    engine.dispose()
