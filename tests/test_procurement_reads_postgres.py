"""Actual PostgreSQL projection/search/JSON detail proof in an isolated schema."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlalchemy.orm import Session
from apps.api.domains import paged_lists, procurement_reads
from apps.api.services import procurement_reads as service
from apps.api.models import SKU
from apps.api.security import actor
from apps.api.workspace_models import InventoryIssue, PurchaseOrder, Receipt, Supplier
from test_postgres import postgres  # noqa: F401


def test_postgres_pages_unicode_cost_privacy_and_allocations(postgres, monkeypatch):
    instant = datetime(2030, 1, 2, tzinfo=timezone.utc)
    for module in (paged_lists, procurement_reads, service): monkeypatch.setattr(module, 'now', lambda: instant)
    with Session(postgres) as db:
        db.add(SKU(id='sku', tenant_id='one', code='ЁЖ100%_', name='Товар', category='other', stock=3, price=Decimal('9'), cost=Decimal('7')))
        db.add(Supplier(id='supplier', tenant_id='one', name='Фирма', country='RU', language='ru', lead_days=1, moq=1, pack_size=1))
        for index in range(27):
            db.add(PurchaseOrder(id=f'order{index:02}', tenant_id='one', sku_id='sku', supplier_id='supplier', quantity=10,
                unit_cost=Decimal('123.45'), expected_on=date(2030, 1, 3), status='in_transit', created_at=instant-timedelta(days=1)))
        db.add(Receipt(id='lot', tenant_id='one', order_id='order00', lot='Партия%_', received=4, defective=1,
            remaining=3, expires_on=date(2030, 1, 3), note='', created_at=instant-timedelta(days=1)))
        db.add(InventoryIssue(id='issue', tenant_id='one', sku_id='sku', quantity=1, reference='Отпуск', purpose='Основание', actor='PRIVATE-ACTOR',
            allocations=[{'receipt_id':'lot','quantity':1,'lot':'Партия%_','expires_on':'2030-01-03'}], created_at=instant-timedelta(days=1)))
        db.commit()
    app = FastAPI(); app.state.engine = postgres; app.include_router(procurement_reads.router)
    user = {'id':'reader','tenant_id':'one','roles':['logistician'],'demo':False}; app.dependency_overrides[actor] = lambda: user
    sql = []
    def record(conn, cursor, statement, parameters, context, executemany): sql.append(statement.lower())
    event.listen(postgres, 'before_cursor_execute', record)
    try:
        with TestClient(app) as client:
            first = client.get('/purchase-orders-page', params={'q':'ёж100%_'}); assert first.status_code == 200, first.text
            data = first.json(); assert len(data['items']) == 25 and data['has_more']
            assert all('unit_cost' not in row for row in data['items'])
            second = client.get('/purchase-orders-page', params={'q':'ёж100%_', 'cursor':data['next_cursor']})
            assert second.status_code == 200 and len(second.json()['items']) == 2
            assert not any('purchase_orders.unit_cost' in statement for statement in sql)
            assert client.get('/purchase-orders-page', params={'q':'ёж100__'}).json()['items'] == []
            user['roles'] = ['buyer']
            order = client.get('/procurement-read/orders/order00'); assert order.status_code == 200, order.text
            assert order.json()['total'] == '1234.50' and order.json()['accepted'] == 4 and order.json()['outstanding'] == 6
            lots = client.get('/inventory/lots-page?state=usable'); assert lots.status_code == 200, lots.text
            assert lots.json()['items'][0]['remaining'] == 3
            issue = client.get('/procurement-read/issues/issue'); assert issue.status_code == 200, issue.text
            assert issue.json()['allocations'][0]['source_available'] is True and 'PRIVATE-ACTOR' not in issue.text
    finally: event.remove(postgres, 'before_cursor_execute', record)
