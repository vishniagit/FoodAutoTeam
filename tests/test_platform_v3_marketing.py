"""M19 uses only the local journal, offers and synthetic visitor traffic."""
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

from apps.api.domains.platform_v3 import router
from apps.api.domains.notifications import router as notifications
from apps.api.marketing_models import ShortLinkClick, ShortLinkDay
from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
from apps.api.models import Audit, Base, Notification, SKU, now
from apps.api.opex_models import OpexEntry
from apps.api.platform_main import create_app
from apps.api.security import actor
from apps.api.services import marketing_links, marketing_worker
from apps.api.services.published_media import PublicMediaLimiter

P = '/v3/marketing'
DAY = date(2026, 11, 18)


@pytest.fixture
def market(tmp_path, monkeypatch):
    monkeypatch.setenv('PUBLIC_SHORT_BASE_URL', 'https://short.example.test')
    monkeypatch.setattr(marketing_links, 'today', lambda: DAY)
    eng = create_engine(f'sqlite:///{tmp_path}/market.db')
    Base.metadata.create_all(eng)
    with Session(eng) as db:
        for sku in ('tea', 'fruit', 'without'):
            db.add(SKU(id=sku, tenant_id='one', code=sku, name=sku, status='active', category='food', stock=1,
                       price=100, cost=50))
        for provider in ('wb', 'ozon'):
            for key in ('primary', 'inactive'):
                account = f'{provider}-{key}'
                db.add(MarketplaceAccount(id=account, tenant_id='one', provider=provider, account_key=key,
                                          label=provider, secret_ref='test'))
                for sku, number in [('tea', '1001'), ('fruit', '1002')]:
                    db.add(MarketplaceOffer(tenant_id='one', account_id=account, sku_id=sku,
                                            external_sku=number if key == 'primary' else f'{number}2'))
        db.commit()
    user = {'id': 'head', 'tenant_id': 'one', 'roles': ['head'], 'demo': False}
    app = FastAPI()
    app.state.engine = eng
    app.include_router(router)
    app.include_router(notifications)
    app.dependency_overrides[actor] = lambda: user
    public = create_app()
    public.state.engine = eng
    yield SimpleNamespace(client=TestClient(app), public=TestClient(public, follow_redirects=False),
                          db=eng, user=user, public_app=public)
    eng.dispose()


def successful(result, status=200):
    assert result.status_code == status, result.text
    return result.json()


def creator(c, name='Блогер'):
    return successful(c.post(P+'/creators', json={'name': name, 'platform': 'telegram', 'aliases': ['Ежик']}), 201)


def placement(c, who, **fields):
    values = {'creator_id': who['id'], 'title': 'Осенний выход', 'planned_on': str(DAY), 'format': 'post',
              'status': 'agreed', **fields}
    items = [{'sku_id': sku, 'providers': ['wb', 'ozon']} for sku in ('tea', 'fruit')]
    return successful(c.post(P+'/placements', json={'items': items, **values}), 201)


def add_expense(engine, identity, cost='100.00', day=DAY, name='ИП «Ёжик»', tenant='one'):
    with Session(engine) as db:
        db.add(OpexEntry(id=identity, tenant_id=tenant, day=day, amount=Decimal(cost), category='Реклама',
                         category_code='ads', counterparty=name, created_by='test'))
        db.commit()


def test_empty_and_permissions(market):
    c = market.client
    for path in ('creators', 'placements', 'links', f'links/days?since={DAY}&until={DAY}'):
        assert successful(c.get(f'{P}/{path}')) == []
    assert successful(c.get(P+'/expenses')) == {'items': [], 'has_more': False}
    week = successful(c.get(P+'/week'))
    assert {k: week[k] for k in ('upcoming', 'yesterday')} == {'upcoming': [], 'yesterday': []}
    # V25: the week block always says what was spent on ads (zero here) and why.
    assert week['spend']['placements'] == 0 and week['spend']['reason']
    who = creator(c)
    row = placement(c, who, planned_cost='100')
    add_expense(market.db, 'expense')
    market.user['roles'] = ['designer']
    assert c.get(P+'/placements').status_code == 403
    market.user['roles'] = ['product_manager']
    assert c.post(P+'/creators', json={'name': 'Другой', 'platform': 'other'}).status_code == 403
    assert successful(c.get(P+'/expenses'))['items'][0]['amount'] is None
    assert successful(c.get(f'{P}/placements/{row["id"]}'))['planned_cost'] is None
    budget = successful(c.get(f'{P}/calendar?since={DAY}&until={DAY}&month={DAY}'))['budget']
    assert all(v is None for v in budget.values())
    market.user['roles'] = ['marketplace_manager']
    assert c.post(P+'/expenses/attach', json={'opex_entry_id': 'expense', 'placement_id': row['id']}).status_code == 403
    assert c.post(P+'/import/apply', json={'preview_hash': 'a'*64}).status_code == 403
    assert len(placement(c, who)['links']) == 4
    assert c.post(P+'/placements', json={'creator_id': who['id'], 'title': 'Недоступная сумма',
        'planned_on': str(DAY), 'format': 'post', 'status': 'planned', 'planned_cost': '1'}).status_code == 403
    market.user['tenant_id'] = 'two'
    for path in (f'creators/{who["id"]}', f'placements/{row["id"]}', f'links?placement_id={row["id"]}'):
        assert c.get(f'{P}/{path}').status_code == 404


def test_lifecycle_short_links_and_cas(market):
    c = market.client
    who = creator(c)
    assert successful(c.get(f'{P}/creators/{who["id"]}'))['name'] == 'Блогер'
    row = placement(c, who, items=[{'sku_id': sku, 'providers': ['wb', 'ozon']} for sku in ('tea','fruit','without')])
    assert len(row['links']) == 4
    assert {m['provider'] for item in row['items'] for m in item['missing']} == {'wb', 'ozon'}
    uri = f'{P}/placements/{row["id"]}'
    payload = {'version': row['version'], 'items': [{'sku_id': 'fruit', 'providers': ['wb', 'ozon']}]}
    updated = successful(c.put(uri+'/items', json=payload))
    assert len(updated['links']) == 4 and sum(l['active'] for l in updated['links']) == 2
    assert c.put(uri+'/items', json=payload).status_code == 409
    updated = successful(c.patch(uri, json={'version': updated['version'], 'planned_on': str(DAY+timedelta(days=1))}))
    active = [l for l in updated['links'] if l['active']]
    assert len(active) == 2
    assert market.public.get('/go/'+active[0]['code'], headers={'user-agent':'Chrome'}).headers['location'] in {
        'https://www.wildberries.ru/catalog/1002/detail.aspx', 'https://www.ozon.ru/product/1002/'}
    link = active[0]
    endpoint = f'{P}/links/{link["id"]}?version={link["version"]}'
    assert not successful(c.delete(endpoint))['active']
    assert c.delete(endpoint).status_code == 409
    bulk = successful(c.post(P+'/placements/bulk-status', json={'status': 'cancelled',
                      'items': [{'id': row['id'], 'version': updated['version']}]}))
    assert bulk[0]['status'] == 'cancelled' and not any(l['active'] for l in bulk[0]['links'])
    cancelled = successful(c.delete(uri, params={'version': bulk[0]['version']}))
    assert cancelled['status'] == 'cancelled'
    revised = successful(c.put(f'{P}/creators/{who["id"]}', json={'version': who['version'],
                         'name': 'Блогер 2', 'platform': who['platform']}))
    assert revised['name'] == 'Блогер 2'
    assert successful(c.delete(f'{P}/creators/{who["id"]}', params={'version': revised['version']}))['archived']
    assert len(successful(c.get(P+'/products'))) == 3
    assert successful(c.post(P+'/links/catalog'))['created'] == 4
    assert successful(c.post(P+'/links/catalog'))['created'] == 0
    manual = successful(c.post(P+'/links', json={'sku_id': 'tea', 'provider': 'wb', 'label': '=1+2'}), 201)
    assert manual['url'] == f'https://short.example.test/go/{manual["code"]}'
    assert c.post(P+'/links', json={'sku_id': 'without', 'provider': 'wb'}).status_code == 422
    qr = c.get(P+'/links/'+manual['id']+'/qr')
    assert qr.status_code == 200 and qr.headers['content-type'].startswith('image/svg+xml')
    assert '<svg' in qr.text and qr.headers['cache-control'] == 'no-store'
    workbook = load_workbook(BytesIO(c.get(P+'/links/xlsx').content))
    assert any(cell.value == '=1+2' and cell.data_type == 's' for cell in workbook.active['E'])
    assert successful(c.get(f'{P}/markers?sku_id=tea&since={DAY}&until={DAY}'))['items'] == []
    published = successful(c.put(uri, json={
        'title': 'Выход', 'version': cancelled['version'], 'creator_id': who['id'], 'format': 'post', 'status': 'published',
        'planned_on': str(DAY), 'published_at': f'{DAY}T18:00:00+03:00', 'items': [{'sku_id':'tea','providers':['wb']}],
    }))
    assert successful(c.get(f'{P}/markers?sku_id=tea&since={DAY}&until={DAY}'))['items'][0]['placement_id'] == published['id']


def test_public_clicks_failure_rate_limits_and_daily_projection(market, monkeypatch):
    c = market.client
    fixed_instant = now().replace(year=2026, month=11, day=18, hour=12)
    monkeypatch.setattr(marketing_links, 'now', lambda: fixed_instant)
    link = successful(c.post(P+'/links', json={'sku_id': 'tea', 'provider': 'wb'}), 201)
    path = '/go/'+link['code']
    headers = {'user-agent': 'Mozilla Firefox Desktop', 'referer': 'https://example.org/path?private=1'}
    for _ in range(2):
        response = market.public.get(path, headers=headers)
        assert response.status_code == 302
        assert response.headers['location'] == 'https://www.wildberries.ru/catalog/1001/detail.aspx'
        assert response.headers['referrer-policy'] == 'no-referrer-when-downgrade'
        assert response.headers['cache-control'] == 'no-store' and 'set-cookie' not in response.headers
    assert market.public.get(path, headers={'user-agent': 'TelegramBot'}).status_code == 302
    assert market.public.head(path, headers=headers).status_code == 302
    assert market.public.get('/go/UNKNOWNX').status_code == 404
    assert 'Ссылка не найдена' in market.public.get('/go/UNKNOWNX').text
    with Session(market.db) as db:
        clicks = list(db.scalars(select(ShortLinkClick).order_by(ShortLinkClick.created_at)))
        assert len(clicks) == 4 and clicks[0].referrer_host == 'example.org'
        assert clicks[0].visitor_hash == clicks[1].visitor_hash and len(clicks[0].visitor_hash) == 64
        assert {'ip', 'user_agent'}.isdisjoint({col.name for col in ShortLinkClick.__table__.columns})
    data = successful(c.get(P+'/links/days', params={'since': DAY, 'until': DAY, 'link_id': link['id']}))
    assert data == [{'day': str(DAY), 'clicks': 2, 'unique_visitors': 1, 'bot_clicks': 2}]
    def broken(*args):
        raise RuntimeError('fixture error')
    monkeypatch.setattr(marketing_links, 'record_click', broken)
    assert market.public.get(path).status_code == 302
    market.public_app.state.short_limiter = PublicMediaLimiter(limit=1)
    assert market.public.get(path).status_code == 302
    assert market.public.get(path).status_code == 429
    assert not successful(c.delete(P+'/links/'+link['id'], params={'version': link['version']}))['active']
    market.public_app.state.short_limiter = PublicMediaLimiter()
    assert market.public.get(path).status_code == 404


def test_expense_suggestions_split_import_and_calendar(market):
    c = market.client
    add_expense(market.db, 'ads', '100.00')
    add_expense(market.db, 'ads-history', '200.00', DAY - timedelta(days=70), 'Исторический блогер')
    add_expense(market.db, 'foreign', '1000.00', tenant='two')
    who = creator(c)
    row = placement(c, who, planned_cost='80.00')
    another = placement(c, who, planned_cost='100.00')
    found = successful(c.get(P+'/expenses', params={'q': 'ads'}))['items'][0]
    assert found['id'] == 'ads' and found['suggestions'][0]['id'] == another['id']
    pair = {'opex_entry_id': 'ads', 'placement_id': row['id']}
    successful(c.post(P+'/expenses/dismiss', json=pair))
    assert [m['id'] for m in successful(c.get(P+'/expenses', params={'q': 'ads'}))['items'][0]['suggestions']] == [another['id']]
    successful(c.post(P+'/expenses/attach', json={**pair, 'amount_share': '40'}))
    other_pair = {'opex_entry_id': 'ads', 'placement_id': another['id']}
    assert c.post(P+'/expenses/attach', json=other_pair).status_code == 409
    successful(c.post(P+'/expenses/attach', json={**other_pair, 'amount_share': '60', 'matched_by':'auto_confirmed'}))
    with Session(market.db) as db:
        entry = db.get(OpexEntry, 'ads')
        assert (entry.amount, entry.category_code, entry.day, entry.version) == (Decimal(100), 'ads', DAY, 1)
        assert db.scalar(select(Audit).where(Audit.action == 'marketing.expense_linked'))
    totals = successful(c.get(f'{P}/calendar?since={DAY}&until={DAY}&month={DAY}'))['budget']
    assert list(map(Decimal, totals.values())) == [Decimal(180), Decimal(100), Decimal(100), Decimal(0)]
    successful(c.post(P+'/expenses/detach', json=pair))
    assert c.post(P+'/expenses/detach', json=pair).status_code == 404
    associations = successful(c.get(P+'/expenses/associations', params={'ids':'ads,foreign'}))
    assert list(associations) == ['ads'] and associations['ads'][0]['id'] == another['id']
    preview = successful(c.get(P+'/import/preview'))
    assert len(preview['items']) == 2 and 'Исторический блогер' in preview['creators']
    assert c.post(P+'/import/apply', json={'preview_hash': 'a'*64}).status_code == 409
    payload = {'preview_hash': preview['preview_hash']}
    assert successful(c.post(P+'/import/apply', json=payload))['created'] == 2
    assert successful(c.post(P+'/import/apply', json=payload))['created'] == 0
    assert not successful(c.get(P+'/import/preview'))['items']
    rows = successful(c.get(P+'/placements'))
    assert sum(r['needs_review'] for r in rows) == 2


def test_worker_catalog_retention_and_inbox(market, monkeypatch, moscow_instant):
    # The worker and the inbox both import the same Moscow business clock.
    monkeypatch.setattr(marketing_links, 'now', lambda: moscow_instant)
    day = moscow_instant.date()
    c = market.client
    who = creator(c)
    placement(c, who, title='Завтрашний выход', planned_on=str(day+timedelta(days=1)), items=[])
    placement(c, who, title='Внесите охват', planned_on=str(day-timedelta(days=1)), items=[])
    link = successful(c.post(P+'/links', json={'sku_id': 'tea', 'provider': 'wb'}), 201)
    old = moscow_instant-timedelta(days=410)
    marketing_links.record_click(market.db, link['id'], 'one', old, 'h'*64, None, 'desktop', False)
    assert marketing_worker.tick(market.db) == {'links':4,'reminders':2,'expired':1}
    assert not any(marketing_worker.tick(market.db).values())
    with Session(market.db) as db:
        assert len(list(db.scalars(select(Notification)))) == 2
        assert not list(db.scalars(select(ShortLinkClick)))
        assert db.scalar(select(ShortLinkDay.clicks)) == 1
    inbox = successful(c.get('/notifications/inbox'))
    assert {item['kind'] for item in inbox['items']} == {'marketing.tomorrow','marketing.overdue'}
    market.user['id'] = 'colleague'
    assert not successful(c.get('/notifications/inbox'))['items']


def test_migration_upgrade_downgrade_and_metadata(tmp_path):
    from alembic import command
    from alembic.config import Config
    from historical_operating_schema import M19_TABLES
    db = create_engine(f'sqlite:///{tmp_path}/migration.db')
    config = Config('alembic.ini')
    with db.connect() as connection:
        config.attributes['connection'] = connection
        command.upgrade(config, 'a16a1b2c3d4e')
        assert not M19_TABLES & set(inspect(connection).get_table_names())
        command.upgrade(config, 'head')
        assert M19_TABLES <= set(inspect(connection).get_table_names())
        command.check(config)
        command.downgrade(config, 'a16a1b2c3d4e')
        assert not M19_TABLES & set(inspect(connection).get_table_names())
    db.dispose()
