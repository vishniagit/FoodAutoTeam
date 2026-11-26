"""Catalog identity at API boundaries, including preexisting snapshots and drafts."""
from datetime import timedelta
from io import BytesIO

from openpyxl import load_workbook
from sqlalchemy.orm import Session

from apps.api.marketplace_analytics_models import MarketplaceAnalyticsSnapshot
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceJob, MarketplaceOffer
from apps.api.models import now
from apps.api.mp_action_models import MPAction
from apps.api.services import marketplace_analytics, sku_lifecycle
from test_catalog_matrix_mx1 import ACTOR, TENANT, offer, sku
from test_platform_api_core import client, engine, offline  # noqa: F401

NAME = 'Название из матрицы'
CARD = 'Заголовок WB'
UNLINKED = 'Несвязанная карточка · не связан с товаром'
ANALYTICS = '/v3/reports/marketplace-analytics/wb'


def test_offers_facts_and_historical_projections(client, engine, monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID', TENANT)
    day = sku_lifecycle.today() - timedelta(days=1)
    with Session(engine) as db:
        sku(db, 'product', 'PRODUCT', NAME)
        offer(db, 'linked', 'wb', '100', 'product', name=CARD)
        offer(db, 'unlinked', 'wb', '200', name='Несвязанная карточка')
        db.get(MarketplaceAccount, 'wb').account_key = 'primary'
        for external in ('100', '200'):
            for kind, category in [('sales', 'sale'), ('reviews', 'review'), ('questions', 'waiting'), ('orders', 'order')]:
                key = f'{kind}-{external}'
                db.add(MarketplaceFact(id=key, tenant_id=TENANT, account_id='wb', kind=kind, source_id=key,
                    external_sku=external, day=day, category=category, quantity=4, amount=120,
                    raw={'productDetails': {'productName': CARD}, 'text': 'Проверка'}, payload_hash=key, job_id=kind))
            db.add(MPAction(id=f'action-{external}', tenant_id=TENANT, provider='wb', kind='review_reply',
                subject=CARD, payload={'source_id': f'reviews-{external}', 'text': 'Ответ'},
                preview={'product': {'name': CARD}}, created_by=ACTOR['id']))
        db.add(MarketplaceJob(id='sales', tenant_id=TENANT, account_id='wb', stream_id='sales', kind='sales',
            since=day, until=day, status='done', next_attempt_at=now()))
        db.add(MarketplaceAnalyticsSnapshot(id='snap', tenant_id=TENANT, provider='wb', view='dashboard',
            snapshot_date=day, computed_at=now(), params_version=1,
            rows=[{'sku_id': 'product', 'row_key': 'product', 'name': CARD}],
            summary={'sections': {'top': [{'sku_id': 'product', 'row_key': 'product', 'name': CARD}]}}))
        db.commit()
    for path in ('/v3/feedback', '/v3/actions', f'/v3/sales/marketplaces?period={day}:{day}&provider=wb'):
        response = client.get(path)
        assert response.status_code == 200, response.text
        assert NAME in response.text and UNLINKED in response.text
        # The original subject of historical actions is still available in the record.
        if path == '/v3/actions':
            assert {row['preview']['product']['name'] for row in response.json()['items']} == {NAME, UNLINKED}
        else:
            assert CARD not in response.text
    assert client.get('/v3/actions/action-100').json()['preview']['product']['name'] == NAME
    products = client.get('/v3/sales/search-clusters').json()['products']
    assert {row['title'] for row in products} == {NAME, UNLINKED}
    snapshot = client.get(ANALYTICS + '/snapshot').json()
    assert snapshot['rows'][0]['name'] == NAME
    assert snapshot['sections'][0]['rows'][0]['name'] == NAME
    response = client.get(ANALYTICS + '/xlsx')
    assert response.status_code == 200
    workbook = load_workbook(BytesIO(response.content), read_only=True)
    assert any(NAME in row for sheet in workbook for row in sheet.values)
    workbook.close()
    with Session(engine) as db:
        assert db.get(MarketplaceOffer, 'linked').name == CARD
        assert db.get(MPAction, 'action-100').preview['product']['name'] == CARD
        assert db.get(MarketplaceAnalyticsSnapshot, 'snap').rows[0]['name'] == CARD
        report = marketplace_analytics.report(db, ACTOR, 'orders', day, day, 'wb')
        assert {row['name'] for row in report['rows']} == {NAME, UNLINKED}
        assert {row['label'] for row in report['groups']} == {NAME, UNLINKED}
