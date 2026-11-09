"""Selection before SKU creation: unknown money, evidence revisions and committee."""
from copy import deepcopy
from datetime import date, timedelta
from uuid import uuid4
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from test_workspace import sku
from apps.api.main import app
from apps.api.models import Task
from apps.api.security import actor
from apps.api.discovery_models import DiscoveryAssessment, DiscoveryCandidate, DiscoveryIdeaLink, DiscoverySearch
from apps.api.calculation_models import CalculationRecord


def candidate(client, mode='opportunities', **fields):
    response = client.post('/v2/discovery/manual', json={'request_key': str(uuid4()),
        'brief': {'mode': mode, 'query': 'Гранола без добавленного сахара', 'category': 'Бакалея'},
        'name': 'Гранола новая' if mode == 'opportunities' else 'Фабрика гранолы',
        'url': 'https://factory.example/granola', 'excerpt': 'Гранола в дой-паке; производитель предлагает выпуск под СТМ.'})
    assert response.status_code == 201, response.text
    return response.json()['candidates'][0]


def inputs(**values):
    return {'channel': 'wb', 'unit': 'Упаковка 250 г', 'price': '500', 'cost': '120', 'fees_pct': '20', 'ads_pct': '10',
        'logistics': '30', 'fulfillment': '10', 'returns_unit': '5', 'tax_unit': '15', 'other_per_unit': '10',
        'batch_units': 1000, 'moq': 500, 'pack_units': 10, 'monthly_units': 200, 'setup_cost': '10000',
        'freight': '5000', 'working_capital': '20000', 'source_ref': 'КП №12 и расчёт расходов, налоги подтверждены',
        'demand_evidence': 'План продакта по явно выбранному аналогу', 'source_checked': True, **values}


def save(client, c, data=None, key=None):
    path = '/v2/discovery/candidates/' + c['id']
    data = data or inputs()
    preview = client.post(path + '/assessment-preview', json={'inputs': data})
    assert preview.status_code == 200, preview.text
    body = {'inputs': data, 'version': c['version'], 'preview_hash': preview.json()['preview_hash'], 'request_key': key or str(uuid4())}
    response = client.post(path + '/assessments', json=body)
    assert response.status_code == 200, response.text
    return response.json(), body


def test_partial_candidate_does_not_require_sku_or_invent_expenses(client):
    login(client); c = candidate(client)
    r, _ = save(client, c, inputs(logistics=None, monthly_units=None))
    result = r['snapshot']['result']
    assert result['state'] == 'preliminary' and result['contribution'] is None
    assert result['preliminary_contribution'] == '280.00' and result['payback_months'] is None
    assert result['investment'] == '155000.00'
    assert {m['key'] for m in result['missing']} == {'logistics', 'monthly_units'}
    assert not r['has_new_data']


@pytest.mark.parametrize('channel', ['wb', 'ozon', 'ym', 'b2b'])
def test_full_economics_uses_common_formula_for_explicit_rates(client, channel):
    login(client); c = candidate(client)
    r, _ = save(client, c, inputs(channel=channel))
    value = r['snapshot']['result']
    assert value['contribution'] == '160.00' and value['margin_pct'] == '32.00'
    assert value['investment'] == '155000.00' and value['monthly_contribution'] == '32000.00'
    assert value['payback_months'] == '4.84' and value['break_even_units'] == 94
    assert value['unit'] == 'Упаковка 250 г' and value['state'] == 'scenario'


def test_negative_contribution_has_no_payback_and_explicit_zero_is_known(client):
    login(client); c = candidate(client)
    r, _ = save(client, c, inputs(price='150', tax_unit='0'))
    value = r['snapshot']['result']
    assert float(value['contribution']) < 0 and value['payback_months'] is None and value['break_even_units'] is None
    assert not value['missing'] and value['warnings']


def test_assessment_cas_retry_and_immutable_history(client):
    login(client); c = candidate(client)
    first, body = save(client, c)
    path = '/v2/discovery/candidates/' + c['id'] + '/assessments'
    assert client.post(path, json=body).json()['id'] == first['id']
    assert client.post(path, json={**body, 'inputs': inputs(price='501')}).status_code == 409
    assert client.post(path, json={**body, 'request_key': str(uuid4())}).status_code == 409
    second, _ = save(client, {**c, 'version': first['version']}, inputs(price='510'))
    assert second['revision'] == 2
    rows = client.get(path).json()['items']
    assert len(rows) == 2 and rows[1]['snapshot']['inputs']['price'] == '500'
    with Session(app.state.engine) as db:
        row = db.get(DiscoveryAssessment, first['id']); row.source_hash = 'x'
        with pytest.raises(ValueError, match='append-only'): db.commit()


def test_updated_weekly_sources_do_not_overwrite_old_assessment(client):
    login(client); c = candidate(client)
    first, _ = save(client, c)
    with Session(app.state.engine) as db:
        original = db.get(DiscoverySearch, c['search_id'])
        later = DiscoverySearch(tenant_id='demo', creator=original.creator, actor_roles=original.actor_roles,
            request_key=str(uuid4()), request_hash=original.request_hash, brief=original.brief,
            status='completed', sources=deepcopy(original.sources), created_at=original.created_at + timedelta(days=7))
        db.add(later); db.flush()
        old = db.get(DiscoveryCandidate, c['id'])
        db.add(DiscoveryCandidate(tenant_id='demo', search_id=later.id, identity_key=old.identity_key, name=old.name,
            source_url=old.source_url, summary='Теперь другая фасовка и MOQ', facts=[], unknowns=['MOQ']))
        db.commit()
    path = '/v2/discovery/candidates/' + c['id']
    record = client.get(path + '/assessments').json()['items'][0]
    assert record['has_new_data'] and record['snapshot'] == first['snapshot']
    response = client.post(path + '/idea', json={'version': first['version'], 'assessment_id': first['id'], 'title': 'Новая гранола', 'concept': 'Новый вкус гранолы'})
    assert response.status_code == 409
    revised, _ = save(client, {**c, 'version': first['version']})
    assert revised['revision'] == 2 and not revised['has_new_data']


def test_idea_keeps_sources_idempotency_and_low_margin_is_advisory(client):
    login(client); c = candidate(client)
    r, _ = save(client, c, inputs(price='150'))
    path = '/v2/discovery/candidates/' + c['id'] + '/idea'
    body = {'version': r['version'], 'assessment_id': r['id'], 'title': 'Новая гранола', 'concept': 'Новый вкус гранолы'}
    created = client.post(path, json=body)
    assert created.status_code == 200, created.text
    assert client.post(path, json=body).json()['idea_id'] == created.json()['idea_id']
    idea = next(i for i in client.get('/v2/products/ideas').json()['items'] if i['id'] == created.json()['idea_id'])
    assert idea['research']['candidate_id'] == c['id'] and not idea['margin_ok']
    assert client.patch('/ideas/' + idea['id'], json={'version': idea['version'], 'action': 'submit'}).status_code == 200
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(DiscoveryIdeaLink)) == 1


def test_product_and_manufacturer_actions_are_distinct(client):
    login(client); manufacturer = candidate(client, 'manufacturers')
    r, _ = save(client, manufacturer)
    assert client.post('/v2/discovery/candidates/' + manufacturer['id'] + '/idea', json={
        'version': r['version'], 'assessment_id': r['id'], 'title': 'Новая гранола', 'concept': 'Новый вкус гранолы'}).status_code == 422
    product = candidate(client)
    assert client.post('/v2/discovery/candidates/' + product['id'] + '/promote', json={'version': 1, 'name': 'Фабрика гранолы',
        'country': 'Россия', 'lead_days': 30, 'moq': 10, 'pack_size': 10, 'conditions_source': 'КП производителя'}).status_code == 422


@pytest.mark.parametrize('field', ['price', 'cost', 'fees_pct'])
def test_idea_transfer_never_silently_rounds_an_estimate(client, field):
    login(client); c = candidate(client); r, _ = save(client, c, inputs(**{field: '20.123'}))
    response = client.post('/v2/discovery/candidates/' + c['id'] + '/idea', json={'version': r['version'],
        'assessment_id': r['id'], 'title': 'Новая гранола', 'concept': 'Новый вкус гранолы'})
    assert response.status_code == 422
    assert client.get('/v2/discovery/candidates/' + c['id'] + '/assessments').json()['items'][0]['snapshot']['inputs'][field] == '20.123'


def test_brief_idempotency_key_fits_existing_calculation_storage(client):
    login(client)
    r = client.post('/v2/discovery/briefs', json={'category': 'Бакалея', 'since': '2026-10-01', 'until': '2026-10-28', 'request_key': 'x' * 65})
    assert r.status_code == 422


def test_shortlist_tasks_deduplicate_and_resolve_from_confirmed_assumptions(client):
    login(client); c = candidate(client)
    path = '/v2/discovery/candidates/' + c['id']
    first = client.patch(path, json={'version': 1, 'status': 'shortlist'}).json()
    second = client.patch(path, json={'version': first['version'], 'status': 'shortlist'}).json()
    with Session(app.state.engine) as db:
        tasks = list(db.scalars(select(Task).where(Task.object_ref == c['id'])))
        assert len(tasks) == 3
        from apps.api.security import PERMISSIONS
        assert all('ideas.read' in PERMISSIONS[t.role] for t in tasks)
        from apps.api.services.tasks_v2 import link
        assert link(tasks[0], None)[0] == '/products/discovery?candidate=' + c['id']
    save(client, second)
    with Session(app.state.engine) as db:
        assert all(t.status == 'done' for t in db.scalars(select(Task).where(Task.object_ref == c['id'])))


def test_other_tenant_and_non_financial_reader_cannot_read_assessments(client):
    login(client); c = candidate(client); save(client, c)
    path = '/v2/discovery/candidates/' + c['id'] + '/assessments'
    app.dependency_overrides[actor] = lambda: {'id': 'other', 'roles': ['head'], 'tenant_id': 'other', 'demo': False}
    assert client.get(path).status_code == 404
    app.dependency_overrides.clear(); login(client, 'designer')
    assert client.get(path).status_code == 403


def test_rejected_candidate_cancels_checks_without_claiming_the_work_was_done(client):
    login(client); c = candidate(client); path = '/v2/discovery/candidates/' + c['id']
    selected = client.patch(path, json={'version': 1, 'status': 'shortlist'}).json()
    response = client.patch(path, json={'version': selected['version'], 'status': 'rejected', 'notes': 'Идея не соответствует ассортименту'})
    assert response.status_code == 200
    with Session(app.state.engine) as db:
        assert all(t.status == 'cancelled' for t in db.scalars(select(Task).where(Task.object_ref == c['id'])))


def test_brief_is_saved_without_external_search_and_keeps_sales_unknown(client):
    login(client); p = sku(client)
    since = date.today() - timedelta(days=30)
    body = {'category': p['category'], 'sku_ids': [p['id']], 'since': str(since), 'until': str(since + timedelta(days=27)), 'request_key': str(uuid4())}
    response = client.post('/v2/discovery/briefs', json=body)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result['products'][0]['id'] == p['id'] and result['proposed_brief']['mode'] == 'opportunities'
    assert client.post('/v2/discovery/briefs', json=body).json()['basis_id'] == result['basis_id']
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(CalculationRecord).where(CalculationRecord.kind == 'discovery_brief')) == 1


def test_review_registration_period_uses_moscow_day_boundaries(client):
    from datetime import datetime, timezone
    from apps.api.workspace_models import Review
    login(client); p = sku(client)
    with Session(app.state.engine) as db:
        for index, registered in enumerate(['2026-10-01T20:59:00', '2026-10-01T21:00:00', '2026-10-02T20:59:00', '2026-10-02T21:00:00']):
            db.add(Review(tenant_id='demo', source_id=str(index), channel='WB', sku_id=p['id'], text='Слишком сладкий вкус',
                rating=2, safety_flag=False, created_at=datetime.fromisoformat(registered).replace(tzinfo=timezone.utc)))
        db.commit()
    r = client.post('/v2/discovery/briefs', json={'category': p['category'], 'sku_ids': [p['id']], 'since': '2026-10-02',
        'until': '2026-10-02', 'request_key': str(uuid4())})
    assert r.status_code == 200, r.text
    assert r.json()['review_topics']['selected_count'] == 2


def test_new_migration_matches_metadata_and_prevents_sql_evidence_changes(client):
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text
    from apps.api.models import Base
    with app.state.engine.connect() as connection:
        assert compare_metadata(MigrationContext.configure(connection, opts={'compare_type': True}), Base.metadata) == []
    login(client); c = candidate(client); save(client, c)
    with pytest.raises(Exception, match='append-only'):
        with app.state.engine.begin() as connection: connection.execute(text('DELETE FROM discovery_assessments'))
    with app.state.engine.begin() as connection:
        config = Config('alembic.ini'); config.attributes['connection'] = connection
        with pytest.raises(RuntimeError, match='Export discovery evidence'): command.downgrade(config, 'q3a7c9e2b4f1')


def test_source_change_between_preview_and_save_is_a_conflict(client):
    login(client); c = candidate(client); path = '/v2/discovery/candidates/' + c['id']
    preview = client.post(path + '/assessment-preview', json={'inputs': inputs()}).json()
    with Session(app.state.engine) as db:
        row = db.get(DiscoveryCandidate, c['id']); row.facts = [{'field': 'price', 'value': 'Новое КП', 'source_url': c['source_url'], 'excerpt': 'Новая цена'}]; db.commit()
    r = client.post(path + '/assessments', json={'inputs': inputs(), 'version': 1, 'preview_hash': preview['preview_hash'], 'request_key': str(uuid4())})
    assert r.status_code == 409
    assert not client.get(path + '/assessments').json()['items']


def test_idea_provenance_does_not_expose_reviews_after_rights_are_removed(client):
    from apps.api.services.discovery_selection import idea_sources
    login(client); c = candidate(client); r, _ = save(client, c)
    snapshot = deepcopy(r['snapshot']); snapshot['sources']['analog'] = {'financial': True, 'reviews_available': True, 'review_topics': {'private': 'review evidence'}}
    with Session(app.state.engine) as db:
        db.add(DiscoveryIdeaLink(tenant_id='demo', candidate_id=c['id'], idea_id='protected-idea', assessment_id=r['id'],
            snapshot={'search_id': c['search_id'], 'candidate': c, 'assessment': snapshot})); db.commit()
        assert 'assessment' not in idea_sources(db, {'id': 'analyst', 'tenant_id': 'demo', 'roles': ['analyst']})['protected-idea']
        assert 'assessment' in idea_sources(db, {'id': 'head', 'tenant_id': 'demo', 'roles': ['head']})['protected-idea']
