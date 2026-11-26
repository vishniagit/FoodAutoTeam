"""Status previews, lifecycle application and workbook round trips on local fixtures."""
from datetime import timedelta
from io import BytesIO

from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from apps.api.marketplace_work_models import MarketplaceFact
from apps.api.main import app
from apps.api.models import Audit, SKU, SkuStatusEvent
from apps.api.security import actor
from apps.api.services import catalog_matrix, sku_lifecycle
from apps.api.services.catalog_matrix_workbook import write_book
from apps.api.workspace_models import BundleComponent
from test_catalog_matrix_mx1 import TENANT, URL, application, offer, preview, sku, workbook
from test_platform_api_core import client, engine, offline, user  # noqa: F401


def test_status_preview_apply_and_export(client, engine):
    with Session(engine) as db:
        for identity, state in [('archive', 'active'), ('pause', 'active'), ('resume', 'paused'),
                                ('restore', 'archived'), ('draft', 'draft'), ('bundle', 'active')]:
            sku(db, identity, identity.upper(), status=state, status_reason='season' if identity == 'resume' else None)
        db.add(SkuStatusEvent(tenant_id=TENANT, sku_id='resume', from_status='draft', to_status='paused',
                              reason='season', actor='owner'))
        db.add(BundleComponent(tenant_id=TENANT, bundle_id='bundle', component_id='archive', quantity=1))
        offer(db, 'card', 'wb', '123', 'archive')
        day = sku_lifecycle.today()
        db.add_all([
            MarketplaceFact(tenant_id=TENANT, account_id='wb', kind='sales', source_id=source,
                            external_sku='123', category=category, day=date, quantity=1, raw={}, payload_hash=source,
                            job_id='fixture')
            for source, category, date in [('recent', 'sale', day - timedelta(days=13)),
                                           ('return', 'return', day)]
        ])
        db.commit()
    rows = [dict(code=code, status=status) for code, status in [
        ('ARCHIVE', 'ВЫВЕДЕНА'), ('PAUSE', 'Не активная'), ('RESUME', 'Новинка'),
        ('RESTORE', 'Действующая'), ('DRAFT', 'выведен'), ('BUNDLE', 'Активен'),
    ]]
    rows[-1]['kind'] = 'Комплектация'
    body = write_book(rows, [('BUNDLE', [('Тестовый товар', 'ARCHIVE', 1)], ['', ''])], [],
                      recipe_statuses={'BUNDLE': 'заморожен'})
    before = preview(client, body)
    choices = {item['code']: item for item in before['items'] if item['kind'] == 'status_differs'}
    assert set(choices) == {'ARCHIVE', 'PAUSE', 'RESUME', 'RESTORE'}
    assert all(item['can_apply'] and not item['default_selected'] for item in choices.values())
    assert choices['ARCHIVE']['status_change']['recent_sales']
    assert choices['ARCHIVE']['status_change']['working_bundles'] == ['BUNDLE']
    assert choices['RESUME']['status_change']['current_reason'] == 'Сезонность'
    assert 'станет черновиком' in choices['RESTORE']['message']
    assert any(item['row'] == 7 and 'Статусы листов расходятся' in item['message'] for item in before['items'])
    payload = application(before, [item['id'] for item in choices.values()])
    response = client.post(URL + '/apply', json=payload)
    assert response.status_code == 200, response.text
    assert client.post(URL + '/apply', json=payload).json() == response.json()
    with Session(engine) as db:
        assert [(db.get(SKU, k).status, db.get(SKU, k).status_reason) for k in
                ('archive', 'pause', 'resume', 'restore', 'draft')] == [
                    ('archived', 'discontinued'), ('paused', 'other'), ('draft', None), ('draft', None), ('draft', None)]
        assert db.get(SKU, 'pause').status_note == 'Статус в матрице: Не активная'
        events = list(db.scalars(select(Audit).where(Audit.action.in_(['catalog.paused', 'catalog.archived', 'catalog.restored']))))
        assert len(events) == 4
        assert all(e.detail['sha256'] == before['sha256'] and e.detail['source'] == 'catalog_matrix' for e in events)
        assert next(e for e in events if e.detail['id'] == 'resume').detail['previous_reason'] == 'season'
    registry = client.get(URL, params={'only_issues': False}).json()['items']
    assert next(item for item in registry if item['code'] == 'ARCHIVE')['status_reason'] == 'Выведен из ассортимента'
    exported = client.get(URL + '/export').content
    parsed = catalog_matrix.parse(exported)
    assert {row['code']: row['status'] for row in parsed['rows']} == {
        'ARCHIVE': 'Выведен', 'PAUSE': 'Не активен', 'RESUME': 'Новинка',
        'RESTORE': 'Новинка', 'DRAFT': 'Новинка', 'BUNDLE': 'Активен'}
    assert parsed['recipes']['BUNDLE']['status'] == 'действующий'
    assert {item['kind'] for item in preview(client, exported)['items']} == {'ok'}


def test_recipe_fallback_and_stale_status(client, engine):
    with Session(engine) as db:
        sku(db, 'some', 'SOME')
        db.commit()
    book = load_workbook(BytesIO(workbook([dict(code='SOME')])))
    sheet = book.worksheets[1]
    sheet['I1'], sheet['A2'], sheet['I2'] = 'Статус', 'SOME', ' ЗАМОРОЖЕНА '
    stream = BytesIO()
    book.save(stream)
    result = preview(client, stream.getvalue())
    item, = [item for item in result['items'] if item['kind'] == 'status_differs']
    assert item['status_change']['target_status'] == 'paused'
    with Session(engine) as db:
        row = db.get(SKU, 'some')
        row.status = 'paused'
        row.version += 1
        db.commit()
    assert client.post(URL + '/apply', json=application(result, [item['id']])).status_code == 409


def test_status_batch_permissions_and_rollback(client, engine, monkeypatch):
    with Session(engine) as db:
        sku(db, 'one', 'ONE')
        sku(db, 'two', 'TWO')
        db.commit()
    workbook_bytes = workbook([dict(code='ONE', status='Выведен'), dict(code='TWO', status='Не активен')])
    app.dependency_overrides[actor] = lambda: user('marketplace_manager')
    result = preview(client, workbook_bytes)
    selection = [item['id'] for item in result['items'] if item['kind'] == 'status_differs']
    assert len(selection) == 2
    assert client.post(URL + '/apply', json=application(result, selection)).status_code == 403
    app.dependency_overrides[actor] = lambda: user('head')
    preview(client, workbook_bytes)
    change = sku_lifecycle.change

    def fail_second(db, user, ids, *args, **kwargs):
        if ids == ['two']:
            raise HTTPException(422, 'Ошибка в последнем пункте пакета')
        return change(db, user, ids, *args, **kwargs)

    monkeypatch.setattr(sku_lifecycle, 'change', fail_second)
    assert client.post(URL + '/apply', json=application(result, selection)).status_code == 422
    with Session(engine) as db:
        assert db.get(SKU, 'one').status == db.get(SKU, 'two').status == 'active'
        assert db.scalar(select(SkuStatusEvent)) is None
        assert db.scalar(select(Audit)) is None
