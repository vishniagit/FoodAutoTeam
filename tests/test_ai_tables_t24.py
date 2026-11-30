"""T24: template gallery, refreshing sources, stale AI values, auto-run, saved views of system sources. Offline only."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.ai_job_models import AIJob
from apps.api.ai_table_models import AITable, AITableRow
from apps.api.models import SKU, now
from apps.api.opex_models import CashCategory, OpexEntry
from apps.api.workspace_models import Review
from apps.api.services import ai_table_sync, ai_table_templates
from test_ai_tables import client, login, no_external_calls, ROOT  # noqa: F401
from test_ai_tables_v2 import mock_codex, drain, enable  # noqa: F401

TEXTS = [('Пришёл раздавленный, упаковка порвана', 1), ('Очень вкусно, возьму ещё', 5), ('Сухой, мало орехов', 3),
         ('Курьер опоздал, пишите ivan.petrov@example.com или +7 916 123-45-67', 2), ('Сладковато, но съедобно', 4),
         ('Нормально', 4)]


def tenant(client):
    return client.get('/v3/me').json()['tenant_id']


def seed_reviews(client, old=True):
    t = tenant(client)
    with Session(app.state.engine) as db:
        sku = db.scalar(select(SKU).where(SKU.tenant_id == t).order_by(SKU.code))
        for i, (text, rating) in enumerate(TEXTS):
            db.add(Review(tenant_id=t, source_id=f't24-{i}', channel='WB', sku_id=sku.id if sku else '', text=text, rating=rating, safety_flag=False))
        db.add(Review(tenant_id=t, source_id='t24-blank', channel='WB', sku_id='', text='Без текста', rating=5, safety_flag=False))
        if old:  # outside the 90-day period of the template
            db.add(Review(tenant_id=t, source_id='t24-old', channel='WB', sku_id='', text='Старый отзыв', rating=5, safety_flag=False,
                          created_at=now() - timedelta(days=120)))
        db.commit()
    return t


def seed_expenses(client):
    t = tenant(client)
    with Session(app.state.engine) as db:
        db.add(CashCategory(tenant_id=t, code='t24_pack', name='Упаковка и тара', kind='opex', direction='out', pnl_code='company_opex'))
        rows = [('Дизайн карточек, октябрь', 'ИП Петров', 'unclassified', '', True), ('Оплата продвижения', 'ООО Вайлдберриз', 'unclassified', '', True),
                ('Аренда склада', 'ООО Склад', 'opex', 'rent', False), ('Сопровождение сайта', 'ИП Иванов', 'opex', 'services', False)]
        for note, who, kind, code, review in rows:
            db.add(OpexEntry(tenant_id=t, day=now().date() - timedelta(days=3), amount=Decimal('1500.50'), category='прочее', note=note,
                             counterparty=who, kind=kind, category_code=code, review=review, direction='out', created_by='seed'))
        db.commit()
    return t


def create(client, template, key=None, **extra):
    return client.post(f'{ROOT}/from-template', json={'template': template, 'request_key': key or str(uuid4()), **extra})


def rows(client, identity):
    response = client.get(f'{ROOT}/{identity}/rows', params={'limit': 500})
    assert response.status_code == 200, response.text
    return response.json()['items']


@pytest.mark.parametrize(('role', 'expected'), [
    ('head', {'reviews', 'expenses', 'seo', 'supplier_prices', 'cost_check'}),
    ('marketplace_manager', {'reviews', 'seo', 'supplier_prices'}),
    ('finance', {'expenses', 'seo', 'supplier_prices', 'cost_check'}),
    ('viewer', set()),
])
def test_gallery_offers_only_readable_templates(client, role, expected):
    login(client, role)
    response = client.get(f'{ROOT}/templates')
    assert response.status_code == 200, response.text
    items = response.json()['items']
    assert {i['id'] for i in items} == expected
    for item in items:
        assert item['title'] and item['outcome'] and len(item['preview']) == 3 and item['columns']


def test_reviews_template_one_step_masked_scoped_and_idempotent(client):
    login(client, 'head'); seed_reviews(client)
    key = str(uuid4())
    before = len(client.get(ROOT).json()['items'])
    response = create(client, 'reviews', key)
    assert response.status_code == 201, response.text
    table = response.json()
    assert table['binding']['target'] == 'source_sync' and table['binding']['template'] == 'reviews'
    assert table['binding']['schedule'] == 'daily' and table['binding']['auto_run'] is False
    assert table['binding']['permissions'] == ['reviews.read']
    ai = {c['key']: c for c in table['columns'] if c['type'] == 'ai'}
    assert {k: c['config']['kind'] for k, c in ai.items()} == {'tone': 'classify', 'topics': 'tags', 'complaint': 'summarize', 'action': 'classify'}
    assert ai['topics']['config']['choices'] == ai_table_templates.TOPICS and ai['topics']['config']['example']
    assert ai['complaint']['config']['run_filter'] == [{'key': 'rating', 'op': 'lte', 'value': '3'}]
    assert next(c for c in table['columns'] if c['key'] == 'src_id')['hidden'] is True
    assert table['views'][0]['sorts'] == [{'key': 'day', 'direction': 'desc'}] and table['views'][0]['hidden_columns'] == ['src_id']
    items = rows(client, table['id'])
    texts = [r['cells']['text'] for r in items]
    assert len(items) >= len(TEXTS) and 'Старый отзыв' not in texts  # last 90 days only
    assert None not in texts and 'Без текста' not in texts  # rating-only reviews have nothing to analyse
    days = [r['cells']['day'] for r in sorted(items, key=lambda r: r['position'])]
    assert days == sorted(days, reverse=True)  # newest first: the 5-row sample takes today's reviews
    leaked = [t for t in texts if 'ivan.petrov@example.com' in t or '123-45-67' in t]
    assert not leaked and any('Курьер опоздал' in t for t in texts)  # masked before it is stored
    again = create(client, 'reviews', key)
    assert again.status_code == 200 and again.json()['id'] == table['id']
    assert len(client.get(ROOT).json()['items']) == before + 1
    # Source cells are filled by the refresh, not by hand.
    row = items[0]
    assert client.patch(f"{ROOT}/{table['id']}/cells", json={'edits': [{'row_id': row['id'], 'key': 'text', 'value': 'x', 'version': row['version']}]}).status_code == 422
    assert client.patch(f"{ROOT}/{table['id']}/cells", json={'edits': [{'row_id': row['id'], 'key': 'tone', 'value': 'Позитив', 'version': row['version']}]}).status_code == 200


def test_template_permissions_and_access_follow_the_source(client):
    login(client, 'viewer')
    assert create(client, 'reviews').status_code == 403
    login(client, 'marketplace_manager')
    assert create(client, 'expenses').status_code == 403  # finance.read
    assert create(client, 'cost_check').status_code == 403
    assert create(client, 'nope').status_code == 404
    login(client, 'head')
    table = create(client, 'cost_check').json()
    team = {'read': ['head', 'marketplace_manager', 'finance'], 'write': ['head', 'marketplace_manager', 'finance']}
    assert client.patch(f"{ROOT}/{table['id']}", json={'name': table['name'], 'acl': team, 'version': table['version']}).status_code == 200
    login(client, 'marketplace_manager')
    assert client.get(f"{ROOT}/{table['id']}").status_code == 403  # shared, but the source needs finance.read
    login(client, 'finance')
    assert client.get(f"{ROOT}/{table['id']}").status_code == 200


def test_expenses_template_uses_company_articles_and_unassigned_rows(client):
    login(client, 'head'); seed_expenses(client)
    response = create(client, 'expenses')
    assert response.status_code == 201, response.text
    table = response.json()
    article = next(c for c in table['columns'] if c['key'] == 'article')
    choices = article['config']['choices']
    assert 'Упаковка и тара' in choices and 'Реклама' in choices and 'Аренда' in choices
    assert 'Поступления' not in choices and 'Оптовая выручка' not in choices  # income articles are not expenses
    assert article['config']['inputs'] == ['counterparty', 'note', 'label'] and article['config']['learn_from_accepted'] is True
    notes = {r['cells']['note'] for r in rows(client, table['id'])}
    assert {'Дизайн карточек, октябрь', 'Оплата продвижения', 'Сопровождение сайта'} <= notes and 'Аренда склада' not in notes
    current = {r['cells']['note']: r['cells']['current'] for r in rows(client, table['id'])}
    assert current['Сопровождение сайта'] == 'Услуги' and current['Оплата продвижения'] is None  # the catch-all article is offered too
    assert set(table['binding']['permissions']) == {'finance.read'}
    amount = next(c for c in table['columns'] if c['key'] == 'amount')
    assert amount['type'] == 'money' and amount['config']['data_class'] == 'finance'


def test_seo_and_cost_templates_create_rows_for_every_product(client):
    login(client, 'head')
    with Session(app.state.engine) as db:
        count = db.scalar(select(func.count()).select_from(SKU).where(SKU.tenant_id == tenant(client)))
    seo = create(client, 'seo').json()
    title = next(c for c in seo['columns'] if c['key'] == 'seo_title')
    assert title['config']['style'] == 'seo_title' and title['config']['max_length'] == 60 and 'эмодзи' in title['config']['instruction']
    assert len(rows(client, seo['id'])) == count and seo['binding']['schedule'] == 'manual'
    cost = create(client, 'cost_check').json()
    check = next(c for c in cost['columns'] if c['key'] == 'check')
    assert check['config']['kind'] == 'score' and not any(ch.isdigit() for ch in check['config']['instruction'])
    assert len(rows(client, cost['id'])) == count


def test_supplier_price_template_imports_file_and_matches_by_name(client):
    login(client, 'head')
    data = 'Наименование,Цена\nЗефир в шоколаде без сахара 25 г,55\nМармелад ягодный 100 г,80\n'.encode()
    preview = client.post(f'{ROOT}/import', params={'filename': 'price.csv'}, content=data, headers={'Content-Type': 'text/csv'})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert create(client, 'supplier_prices').status_code == 422  # file is required
    response = create(client, 'supplier_prices', preview=body['preview'], preview_hash=body['preview_hash'])
    assert response.status_code == 201, response.text
    table = response.json()
    match = next(c for c in table['columns'] if c['key'] == 'our_sku')
    name = next(c for c in table['columns'] if c['type'] == 'text')
    assert match['config']['kind'] == 'match_sku' and match['config']['inputs'] == [name['key']]
    assert len(rows(client, table['id'])) == 2


def test_template_creation_is_atomic(client, monkeypatch):
    login(client, 'head')
    before = len(client.get(ROOT).json()['items'])
    def broken(*args, **kwargs):
        from fastapi import HTTPException
        raise HTTPException(422, 'Источник недоступен')
    with monkeypatch.context() as patched:
        patched.setattr(ai_table_sync, 'load', broken)
        assert create(client, 'seo').status_code == 422
    assert len(client.get(ROOT).json()['items']) == before


def test_refresh_adds_new_rows_keeps_ai_values_and_marks_them_stale(client, mock_codex):
    enable(client); t = seed_reviews(client, old=False)
    table = create(client, 'reviews').json(); identity = table['id']
    run = client.post(f'{ROOT}/{identity}/ai-run', json={'column': 'topics', 'scope': 'sample'})
    assert run.status_code == 202, run.text
    drain()
    decided = client.post(f'{ROOT}/{identity}/ai-runs/accept', json={'filter': {'column': 'topics'}, 'decision': 'accepted'})
    assert decided.status_code == 200 and decided.json()['items'], decided.text
    accepted = {r['row_id'] for r in decided.json()['items']}
    first = next(r for r in rows(client, identity) if r['id'] in accepted)
    assert first['cells']['topics'] and first['stale'] == []
    with Session(app.state.engine) as db:
        source = db.scalar(select(AITableRow).where(AITableRow.id == first['id'])).cells['src_id']
        review = db.get(Review, source); review.text = 'Теперь отзыв про цену'
        db.add(Review(tenant_id=t, source_id='t24-new', channel='WB', sku_id='', text='Новый отзыв', rating=2, safety_flag=False))
        db.commit()
    synced = client.post(f'{ROOT}/{identity}/sync')
    assert synced.status_code == 200, synced.text
    assert synced.json()['added'] == 1 and synced.json()['updated'] == 1 and synced.json()['auto_jobs'] == 0
    after = {r['id']: r for r in rows(client, identity)}
    assert after[first['id']]['cells']['text'] == 'Теперь отзыв про цену'
    assert after[first['id']]['cells']['topics'] == first['cells']['topics']  # the AI value stays
    assert after[first['id']]['stale'] == ['topics']
    assert sum(1 for r in after.values() if r['stale']) == 1
    # «Устаревшие» re-runs exactly that cell.
    estimate = client.post(f'{ROOT}/{identity}/ai-estimate', json={'column': 'topics', 'scope': 'stale'}).json()
    assert estimate['rows'] == 1
    # Again: idempotent; a row a person deleted does not come back.
    again = client.post(f'{ROOT}/{identity}/sync').json()
    assert again['added'] == 0 and again['updated'] == 0
    gone = after[first['id']]
    assert client.request('DELETE', f"{ROOT}/{identity}/rows/{gone['id']}", json={'version': gone['version']}).status_code == 200
    assert client.post(f'{ROOT}/{identity}/sync').json()['added'] == 0


def test_settings_daily_refresh_and_auto_run_with_budget(client, mock_codex, monkeypatch):
    enable(client); t = seed_reviews(client, old=False)
    table = create(client, 'reviews').json(); identity = table['id']
    settings = client.patch(f'{ROOT}/{identity}/source', json={'version': table['version'], 'schedule': 'daily', 'auto_run': True})
    assert settings.status_code == 200, settings.text
    assert settings.json()['binding']['auto_run'] is True
    assert client.patch(f'{ROOT}/{identity}/source', json={'version': table['version'], 'auto_run': False}).status_code == 409
    with Session(app.state.engine) as db:
        db.add(Review(tenant_id=t, source_id='t24-auto', channel='WB', sku_id='', text='Пересорт: пришёл не тот вкус', rating=2, safety_flag=False))
        obj = db.get(AITable, identity); obj.binding = {**obj.binding, 'last_synced_at': (now() - timedelta(days=2)).isoformat()}
        db.commit()
    noon = now().replace(hour=12)
    with Session(app.state.engine) as db:
        assert ai_table_sync.due(db, noon) == 1
        assert ai_table_sync.due(db, noon) == 0  # once per Moscow day
    with Session(app.state.engine) as db:
        obj = db.get(AITable, identity)
        assert obj.binding['last_result']['added'] == 1
        jobs = db.scalar(select(func.count()).select_from(AIJob).where(AIJob.tenant_id == t, AIJob.task_code == 'table_ai_cell'))
        assert 1 <= jobs <= ai_table_sync.AUTO_JOBS * 4  # a few jobs per AI column, not the whole table
    # Over 60 % of the organisation's daily AI limit used: auto-run is skipped.
    monkeypatch.setattr(ai_table_sync, 'used_today', lambda db, tenant: 10 ** 6)
    with Session(app.state.engine) as db:
        db.add(Review(tenant_id=t, source_id='t24-auto2', channel='WB', sku_id='', text='Мятая коробка', rating=3, safety_flag=False))
        db.commit()
        obj = db.get(AITable, identity)
        user = ai_table_sync_user(db, obj)
        assert ai_table_sync.refresh(db, user, obj)['auto_jobs'] == 0


def ai_table_sync_user(db, obj):
    from apps.api.services.ai_table_ai import fresh_user
    return fresh_user(db, {'id': obj.owner, 'tenant_id': obj.tenant_id, 'roles': obj.binding['roles'], 'demo': False})


def test_daily_refresh_skips_when_rights_are_gone(client):
    login(client, 'head'); seed_reviews(client, old=False)
    table = create(client, 'reviews').json()
    with Session(app.state.engine) as db:
        obj = db.get(AITable, table['id'])
        obj.binding = {**obj.binding, 'roles': ['logistician'], 'last_synced_at': None}  # no reviews.read
        db.commit()
        assert ai_table_sync.due(db, now().replace(hour=12)) == 0
        obj = db.get(AITable, table['id'])
        assert obj.binding['last_error'].startswith('Обновление пропущено') and obj.binding['last_attempt_at']



def test_rows_gone_from_source_are_marked_not_deleted(client):
    login(client, 'head'); t = seed_reviews(client, old=False)
    table = create(client, 'reviews').json(); identity = table['id']
    before = rows(client, identity)
    assert before and all(r['gone_on'] is None for r in before)
    with Session(app.state.engine) as db:
        victim = db.scalar(select(AITableRow).where(AITableRow.table_id == identity).order_by(AITableRow.position))
        victim_id, source = victim.id, victim.cells['src_id']
        db.delete(db.get(Review, source)); db.commit()
    synced = client.post(f'{ROOT}/{identity}/sync').json()
    assert synced['gone'] == 1
    after = {r['id']: r for r in rows(client, identity)}
    assert after[victim_id]['gone_on'] and sum(1 for r in after.values() if r['gone_on']) == 1
    first = after[victim_id]['gone_on']
    # The date stays the first day it was missed; a row that comes back loses the mark.
    assert client.post(f'{ROOT}/{identity}/sync').json()['gone'] == 1
    assert {r['id']: r for r in rows(client, identity)}[victim_id]['gone_on'] == first
    with Session(app.state.engine) as db:
        db.add(Review(id=source, tenant_id=t, source_id='t24-back', channel='WB', sku_id='', text='Вернулся', rating=4, safety_flag=False))
        db.commit()
    assert client.post(f'{ROOT}/{identity}/sync').json()['gone'] == 0
    assert all(r['gone_on'] is None for r in rows(client, identity))


def test_rows_that_only_left_the_period_are_not_marked(client):
    login(client, 'head'); seed_reviews(client, old=False)
    table = create(client, 'reviews').json(); identity = table['id']
    with Session(app.state.engine) as db:
        row = db.scalar(select(AITableRow).where(AITableRow.table_id == identity).order_by(AITableRow.position))
        db.get(Review, row.cells['src_id']).created_at = now() - timedelta(days=200)
        row.cells = {**row.cells, 'day': str((now() - timedelta(days=200)).date())}
        db.commit()
    assert client.post(f'{ROOT}/{identity}/sync').json()['gone'] == 0


def test_skipped_daily_refresh_rings_the_owner_once_and_resolves(client):
    login(client, 'head'); seed_reviews(client, old=False)
    table = create(client, 'reviews').json(); identity = table['id']
    with Session(app.state.engine) as db:
        obj = db.get(AITable, identity); roles = obj.binding['roles']
        obj.binding = {**obj.binding, 'schedule': 'daily', 'roles': ['logistician'], 'last_synced_at': None}
        db.commit()
        assert ai_table_sync.due(db, now().replace(hour=12)) == 0
    bell = client.get('/notifications/inbox?state=all&limit=100').json()['items']
    notices = [n for n in bell if n['kind'] == 'table.refresh_failed']
    assert len(notices) == 1 and notices[0]['href'] == '/tables/' + identity and notices[0]['unread']
    assert table['name'] in notices[0]['title'] and notices[0]['priority'] == 'warning'
    # Another person does not see it.
    login(client, 'admin')
    assert not [n for n in client.get('/notifications/inbox?state=all&limit=100').json()['items'] if n['kind'] == 'table.refresh_failed']
    login(client, 'head')
    with Session(app.state.engine) as db:
        obj = db.get(AITable, identity); obj.binding = {**obj.binding, 'roles': roles}; db.commit()
    assert client.post(f'{ROOT}/{identity}/sync').status_code == 200
    notice = next(n for n in client.get('/notifications/inbox?state=all&limit=100').json()['items'] if n['kind'] == 'table.refresh_failed')
    assert notice['resolved_at'] and not notice['unread']


def test_sample_takes_the_first_rows_of_the_view_sort(client):
    login(client, 'head'); seed_reviews(client, old=False)
    table = create(client, 'reviews').json(); identity = table['id']
    from apps.api.ai_table_schemas import AIRun
    from apps.api.services import ai_tables, ai_table_ai
    with Session(app.state.engine) as db:
        obj = db.get(AITable, identity)
        user = ai_table_sync_user(db, obj)
        col = next(c for c in ai_tables.columns(db, obj) if c.key == 'topics')
        plain = ai_table_ai.candidates(db, user, obj, col, AIRun(column='topics', scope='sample'))[1]
        by_rating = ai_table_ai.candidates(db, user, obj, col, AIRun(column='topics', scope='sample',
                                                                     sorts=[{'key': 'rating', 'direction': 'asc'}]))[1]
    ratings = [cells.get('rating') for _, cells, _ in by_rating]
    ratings = [int(r) for r in ratings]
    assert ratings == sorted(ratings) and ratings[0] == 1
    assert [r.id for r, _, _ in plain] != [r.id for r, _, _ in by_rating]

def test_refreshing_copy_of_any_system_source(client):
    login(client, 'head'); seed_reviews(client, old=False)
    response = client.post(f'{ROOT}/system:reviews/copy', json={'name': 'Отзывы · рабочая', 'refresh': True})
    assert response.status_code == 201, response.text
    table = response.json()
    assert table['binding']['target'] == 'source_sync' and table['binding']['source'] == 'reviews'
    assert next(c for c in table['columns'] if c['key'] == 'text')['config']['data_class'] == 'customer_text'
    assert len(rows(client, table['id'])) >= len(TEXTS)
    assert client.post(f"{ROOT}/{table['id']}/sync").json()['added'] == 0
    # Without refresh, reviews still cannot be snapshotted (unchanged P8 rule).
    assert client.post(f'{ROOT}/system:reviews/copy', json={'name': 'x'}).status_code == 422
    snapshot = client.post(f'{ROOT}/system:products/copy', json={'name': 'Товары'}).json()
    assert client.post(f"{ROOT}/{snapshot['id']}/sync").status_code == 422


def test_saved_views_of_system_sources_are_personal(client):
    login(client, 'head')
    body = {'name': 'Активные', 'filters': [{'key': 'status', 'op': 'eq', 'value': 'active'}], 'sorts': [{'key': 'name', 'direction': 'desc'}],
            'group_by': 'status', 'hidden_columns': ['cost']}
    created = client.post(f'{ROOT}/system:products/views', json=body)
    assert created.status_code == 201, created.text
    view = created.json()
    assert [v['id'] for v in client.get(f'{ROOT}/system:products').json()['views']] == [view['id']]
    filtered = client.get(f'{ROOT}/system:products/rows', params={'view_id': view['id']}).json()['items']
    assert all(r['cells']['status'] == 'active' for r in filtered)
    edited = client.patch(f"{ROOT}/system:products/views/{view['id']}", json={**body, 'name': 'Активные ↓', 'version': view['version']})
    assert edited.status_code == 200 and edited.json()['version'] == 2
    assert client.patch(f"{ROOT}/system:products/views/{view['id']}", json={**body, 'version': view['version']}).status_code == 409
    assert client.post(f'{ROOT}/system:products/views', json={**body, 'group_by': 'nope'}).status_code == 422
    login(client, 'marketplace_manager')
    assert client.get(f'{ROOT}/system:products').json()['views'] == []  # personal
    assert client.patch(f"{ROOT}/system:products/views/{view['id']}", json={**body, 'version': 2}).status_code == 404
    assert client.post(f'{ROOT}/system:products/views', json=body).status_code == 201
    login(client, 'viewer')
    assert client.post(f'{ROOT}/system:products/views', json=body).status_code == 403
    login(client, 'head')
    assert client.request('DELETE', f"{ROOT}/system:products/views/{view['id']}", json={'version': 2}).status_code == 200
    assert client.get(f'{ROOT}/system:products').json()['views'] == []


def test_t24_migration_up_down(tmp_path):
    import importlib.util
    from pathlib import Path
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect, text
    from apps.api.models import Base
    path = Path('apps/api/migrations/versions/t24a1b2c3d4e_ai_table_source_views.py')
    spec = importlib.util.spec_from_file_location('t24migration', path); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    assert module.down_revision == 'i23a1b2c3d4e'  # R24 chain: t21 → ff23 → i23 → t24
    engine = create_engine('sqlite:///' + str(tmp_path / 'm.db'))
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        module.op = Operations(MigrationContext.configure(conn)); module.downgrade()
        assert 'ai_table_source_views' not in inspect(conn).get_table_names()
        module.upgrade()
        conn.execute(text("INSERT INTO ai_table_source_views (id, tenant_id, created_at, updated_at, source, owner, name, kind, filters, sorts, "
                          "hidden_columns, column_widths, layout, version) VALUES ('v','t','2026-11-18','2026-11-18','system:products','u','V','grid',"
                          "'[]','[]','[]','{}','{}',1)"))
        changes = [c for c in compare_metadata(MigrationContext.configure(conn, opts={'compare_type': True}), Base.metadata)
                   if 'ai_table_source_views' in repr(c) or 'ix_ai_source_views' in repr(c)]
        assert not changes, changes
        module.downgrade()
        assert 'ai_table_source_views' not in inspect(conn).get_table_names()
