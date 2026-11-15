"""F1b regressions: local snapshots only; every network connection is prohibited."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from test_f1_supply import api, push, stock  # noqa: F401
from apps.api.domains.platform_v3 import fulfillment as router
from apps.api.models import SKU, Audit
from apps.api.warehouse_stock_models import FulfillmentDecision
from apps.api.workspace_models import BundleComponent
from apps.api.services import fulfillment, platform_products, replenishment


@pytest.fixture(autouse=True)
def registry(api):
    api.app.include_router(router.router, prefix='/v3')


def document():
    return {'version': 1, 'prepared_by': fulfillment.CLAUDE, 'source': 'Synthetic F1b fixture',
        'confidence_legend': {'high': 'Точное совпадение', 'medium': 'Проверьте вкус', 'low': 'Нужно решение'},
        'components': [
            {'ff_code': 'CAN', 'ff_name': 'Банка маракуйя', 'name': 'Маракуйя банка', 'action': 'create_component', 'confidence': 'high'},
            {'ff_code': 'MAYBE', 'ff_name': 'Другой вкус', 'name': 'Другой вкус банка', 'action': 'create_component', 'confidence': 'medium'},
            {'ff_code': 'UNKNOWN', 'ff_name': 'Неизвестный продукт', 'action': 'needs_decision', 'confidence': 'low'}],
        'kits': [{'sku': 'A100', 'name': 'Маракуйя 4 банки', 'confidence': 'high', 'components': [{'ff_code': 'CAN', 'qty': 4}]},
            {'sku': 'B100', 'name': 'Сомнительный набор', 'confidence': 'low', 'components': []}]}


def load(api, doc=None):
    push(api, [{'code': 'CAN', 'quantity': 11646}, {'code': 'A100', 'quantity': 7}, {'code': 'MAYBE', 'quantity': 20}])
    with Session(api.app.state.engine) as db:
        result = fulfillment.apply_file(db, 'f1', doc or document(), apply=True)
        db.commit()
    return result


def view(api, **params):
    response = api.get('/v3/supply/fulfillment', params=params)
    assert response.status_code == 200, response.text
    return response.json()


def change(api, row, action='confirm', **extra):
    return api.post('/v3/supply/fulfillment/review', json={'items': [
        {'id': row['id'], 'version': row['version'], 'action': action, **extra}]})


def test_empty_permissions_and_tenant_isolation(api):
    assert view(api)['items'] == []
    assert api.get('/v3/supply/fulfillment/missing/history').status_code == 404
    assert api.post('/v3/supply/fulfillment/articles', json={'code': 'missing'}).status_code == 404
    load(api)
    api.app.state.user['tenant_id'] = 'other'
    assert view(api)['items'] == []
    api.app.state.user['roles'] = ['designer']
    assert api.get('/v3/supply/fulfillment').status_code == 403
    assert api.post('/v3/supply/fulfillment/review', json={'items': [{'id': 'x', 'version': 1, 'action': 'confirm'}]}).status_code == 403
    assert api.post('/v3/supply/fulfillment/articles', json={'code': 'NEW'}).status_code == 403


def test_dry_run_idempotence_stock_math_and_component_filter(api):
    with Session(api.app.state.engine) as db:
        result = fulfillment.apply_file(db, 'f1', document())
        assert result['dry_run'] and result['components_or_links'] == 2
        assert db.scalar(select(func.count()).select_from(FulfillmentDecision)) == 0
        assert db.scalar(select(SKU).where(SKU.code == 'CAN')) is None
    load(api)
    data = view(api)
    kit = next(r for r in data['items'] if r['code'] == 'A100')
    assert kit['ready'] == 7 and kit['can_assemble'] == 11646//4
    assert kit['available'] == 7 + 11646//4
    assert stock(api, next(p['id'] for p in data['products'] if p['code'] == 'MAYBE')) == 0
    assert data['pending'] == 3
    assert len(view(api, status='confirmed_claude', confidence='high')['items']) == 2
    with Session(api.app.state.engine) as db:
        count = db.scalar(select(func.count()).select_from(FulfillmentDecision))
        audit_count = db.scalar(select(func.count()).select_from(Audit))
        result = fulfillment.apply_file(db, 'f1', document(), apply=True)
        db.commit()
        assert all(r['operation'] == 'unchanged' for r in result['items'])
        assert db.scalar(select(func.count()).select_from(FulfillmentDecision)) == count
        assert db.scalar(select(func.count()).select_from(Audit)) == audit_count
        user = api.app.state.user
        assert not any(s.is_component for s in platform_products.catalog(db, user))
        assert {s.code for s in platform_products.catalog(db, user, 'component')} == {'CAN', 'MAYBE'}
        assert platform_products.get(db, user, next(p['id'] for p in data['products'] if p['code'] == 'CAN')).is_component


def test_bulk_confirm_edit_reject_history_cas_and_file_replay(api):
    load(api)
    data = view(api)
    articles = [r for r in data['items'] if r['kind'] == 'article' and r['code'] != 'UNKNOWN']
    response = api.post('/v3/supply/fulfillment/review', json={'items': [
        {'id': r['id'], 'version': r['version'], 'action': 'confirm'} for r in articles]})
    assert response.status_code == 200, response.text
    assert change(api, articles[0]).status_code == 409
    kit = next(r for r in view(api)['items'] if r['code'] == 'A100')
    proposal = deepcopy(kit['proposal']); proposal['components'][0]['quantity'] = 3
    assert change(api, kit, proposal=proposal).status_code == 200
    kit = next(r for r in view(api)['items'] if r['code'] == 'A100')
    assert kit['can_assemble'] == 11646//3
    assert change(api, kit, 'reject').status_code == 200
    rejected = next(r for r in view(api)['items'] if r['code'] == 'A100')
    assert rejected['status'] == 'rejected' and rejected['can_assemble'] is None
    history = api.get('/v3/supply/fulfillment/'+kit['id']+'/history').json()['items']
    assert [h['after']['status'] for h in history] == ['confirmed_claude', 'confirmed_human', 'rejected']
    assert history[0]['actor'] == fulfillment.CLAUDE and history[-1]['actor'] == 'f1'
    with Session(api.app.state.engine) as db:
        fulfillment.apply_file(db, 'f1', document(), apply=True); db.commit()
    assert next(r for r in view(api)['items'] if r['code'] == 'A100')['status'] == 'rejected'


def test_pending_same_code_does_not_leak_and_bulk_failure_rolls_back(api):
    load(api)
    unknown = next(r for r in view(api)['items'] if r['code'] == 'UNKNOWN')
    other = next(r for r in view(api)['items'] if r['code'] == 'MAYBE')
    assert api.post('/v3/supply/fulfillment/review', json={'items': [
        {'id': other['id'], 'version': 1, 'action': 'confirm'},
        {'id': unknown['id'], 'version': 1, 'action': 'confirm'}]}).status_code == 422
    assert next(r for r in view(api)['items'] if r['id'] == other['id'])['status'] == 'pending'
    assert change(api, unknown, proposal={'sku_id': 'foreign'}).status_code == 404
    assert change(api, unknown, proposal={'new_code': 'NEW', 'new_name': 'Новый компонент'}).status_code == 200
    item = next(r for r in view(api)['items'] if r['id'] == unknown['id'])
    assert item['status'] == 'confirmed_human'
    maybe_id = next(p['id'] for p in view(api)['products'] if p['code'] == 'MAYBE')
    assert stock(api, maybe_id) == 0
    with Session(api.app.state.engine) as db:
        evidence = replenishment.context(db, api.app.state.user)
        assert evidence[maybe_id]['fulfillment_blockers']
        line, product, local = __import__('test_replenishment_pipeline').source()
        local['fulfillment_blockers'] = evidence[maybe_id]['fulfillment_blockers']
        assert replenishment.project(line, product, local)['quantity'] is None


def test_registry_owns_existing_rows_and_f1_handles_new_articles(api):
    load(api)
    data = api.get('/v3/supply/warehouse/matching').json()
    assert not {'CAN', 'MAYBE', 'UNKNOWN'} & {r['code'] for r in data['items']}
    assert change(api, next(r for r in view(api)['items'] if r['code'] == 'CAN'), 'reject').status_code == 200
    push(api, [{'code': 'CAN', 'quantity': 999}])
    component_id = next(p['id'] for p in view(api)['products'] if p['code'] == 'CAN')
    assert stock(api, component_id) == 0


def test_kit_validation_self_cycles_and_missing_composition(api):
    load(api)
    kit = next(r for r in view(api)['items'] if r['code'] == 'B100')
    assert change(api, kit).status_code == 422
    assert change(api, kit, proposal={'sku_id': 'b', 'components': [{'sku_id': 'b', 'quantity': 1}]}).status_code == 422
    assert change(api, kit, proposal={'sku_id': 'b', 'components': [{'sku_id': 'foreign', 'quantity': 1}]}).status_code == 404
    assert change(api, kit, proposal={'sku_id': 'b', 'components': [{'sku_id': 'a', 'quantity': 0}]}).status_code == 422
    assert next(r for r in view(api)['items'] if r['code'] == 'B100')['status'] == 'pending'


def test_delivered_document_counts_and_real_dry_run(api):
    doc = json.loads(Path('docs/platform/data/ff-mapping-2026-11-15.json').read_text())
    codes = {c['sku'] for c in doc['components'] if 'sku' in c} | {k['sku'] for k in doc['kits']} | {
        c['sku_component'] for k in doc['kits'] for c in k['components'] if 'sku_component' in c}
    with Session(api.app.state.engine) as db:
        for code in codes:
            db.add(SKU(tenant_id='f1', code=code, name=code, category='', stock=0, price=0, cost=0, status='active'))
        db.commit()
        result = fulfillment.apply_file(db, 'f1', doc)
        assert result['articles'] == 28 and result['components_or_links'] == 27 and result['kits'] == 40
        fulfillment.apply_file(db, 'f1', doc, apply=True); db.commit()
        assert db.scalar(select(func.count()).select_from(FulfillmentDecision)) == 68
        assert db.scalar(select(func.count()).select_from(SKU).where(SKU.is_component.is_(True))) == 25


def test_managed_recipes_require_registry_and_pending_reaches_home(api):
    from apps.api.domains import master_data, workspace_v2
    from apps.api.services.platform_myday import live_state
    api.app.include_router(master_data.router)
    api.app.include_router(workspace_v2.router)
    load(api)
    response = api.put('/master-data/bundles/a', json={'components': [{'component_id': 'b', 'quantity': 2}]})
    assert response.status_code == 409
    response = api.patch('/v2/products/a/data', json={'version': 1, 'name': 'Набор', 'category': 'Еда', 'brand': '', 'is_bundle': False})
    assert response.status_code == 409
    with Session(api.app.state.engine) as db:
        assert live_state(db, api.app.state.user, 'head')['fulfillment_pending'] == 3
        assert live_state(db, {**api.app.state.user, 'roles': ['designer']}, 'designer')['fulfillment_pending'] == 0
    api.app.state.user['roles'] = ['buyer']
    unknown = next(r for r in view(api)['items'] if r['code'] == 'UNKNOWN')
    assert change(api, unknown, proposal={'new_code': 'NEW', 'new_name': 'Новый компонент'}).status_code == 403
    maybe = next(r for r in view(api)['items'] if r['code'] == 'MAYBE')
    assert change(api, maybe).status_code == 200


def test_cli_default_preview_and_apply_are_idempotent(api, tmp_path, monkeypatch, capsys):
    from sqlalchemy import create_engine
    from apps.api.models import Base
    from scripts.ff_mapping_apply import main
    import sys
    database = tmp_path/'cli.db'
    engine = create_engine('sqlite:///'+str(database))
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for code in ('A100', 'B100'):
            db.add(SKU(tenant_id='cli', code=code, name=code, category='', stock=0, price=0, cost=0, status='active'))
        db.commit()
    path = tmp_path/'mapping.json'; path.write_text(json.dumps(document()))
    monkeypatch.setenv('DATABASE_URL', str(engine.url))
    args = ['ff_mapping_apply.py', '--file', str(path), '--tenant', 'cli']
    monkeypatch.setattr(sys, 'argv', args)
    main()
    assert json.loads(capsys.readouterr().out)['dry_run']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(FulfillmentDecision)) == 0
    monkeypatch.setattr(sys, 'argv', [*args, '--apply'])
    main()
    assert not json.loads(capsys.readouterr().out)['dry_run']
    main()
    assert all(r['operation'] == 'unchanged' for r in json.loads(capsys.readouterr().out)['items'])
    engine.dispose()


def test_new_article_can_become_component_through_review(api):
    push(api, [{'code': 'NEW', 'name': 'Новая банка', 'quantity': 9}])
    response = api.post('/v3/supply/fulfillment/articles', json={'code': 'NEW'})
    assert response.status_code == 200, response.text
    assert not response.json()['unchanged']
    assert api.post('/v3/supply/fulfillment/articles', json={'code': 'NEW'}).json()['unchanged']
    row = view(api)['items'][0]
    assert row['status'] == 'pending'
    assert change(api, row, proposal={'new_code': 'NEW', 'new_name': 'Новый компонент'}).status_code == 200
    data = view(api)
    sku = next(p for p in data['products'] if p['code'] == 'NEW')
    assert sku['is_component'] and stock(api, sku['id']) == 9
    assert 'NEW' not in {a['code'] for a in api.get('/v3/supply/warehouse/matching').json()['items']}


def test_file_model_buys_cans_not_kits_and_deducts_ready_stock_once(api):
    load(api)
    with Session(api.app.state.engine) as db:
        can = db.scalar(select(SKU).where(SKU.tenant_id == 'f1', SKU.code == 'CAN'))
        assert can.is_component
        line, kit, evidence = __import__('test_replenishment_pipeline').source()
        kit['id'] = 'a'
        kit['channels'] = {'wb': {'units': 30, 'stock': 0, 'sales_complete': True}}
        leaf = {**deepcopy(kit), 'id': can.id, 'channels': {}}
        projected = replenishment.explode_bundles(db, api.app.state.user, [kit, leaf], {'a': {'own': {'free': 7}}})
        kit, leaf = projected
        channel = leaf['account_channels']['bundle:a:wb']
        assert channel['units'] == 120 and channel['bundle_available'] == 28
        assert replenishment.is_kit(db, 'f1', 'a') and not replenishment.is_kit(db, 'f1', can.id)
        assert replenishment.project(line, kit, evidence)['quantity'] is None
        assert replenishment.project(line, leaf, evidence)['quantity'] is not None


def test_components_do_not_pollute_default_home_attention(api, monkeypatch):
    from apps.api.services import attention_v2
    load(api)
    with Session(api.app.state.engine) as db:
        component = db.scalar(select(SKU).where(SKU.code == 'CAN'))
        key = next(iter(attention_v2.kinds()))
        monkeypatch.setattr(attention_v2, 'flags', lambda *args: {'a': [{'key': key}], component.id: [{'key': key}]})
        result = attention_v2.counts(db, api.app.state.user, 'active')
        assert next(r for r in result['kinds'] if r['key'] == key)['count'] == 1
