"""P11 contracts on SQLite; every outbound socket is blocked by PA2's fixture."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session
from apps.api.domains.platform_v3 import router
from apps.api.domains.platform_v3.schemas import Prefs
from apps.api.marketplace_work_models import MarketplaceFact as Fact
from apps.api.workspace_v2_models import WorkspaceProductDetail
from apps.api.services import mp_action_worker
from test_platform_ops import client, offline, seed  # noqa: F401


def test_insights_provider_trends_denominators_and_empty(client):
    empty = client.get('/v3/feedback/insights').json()
    assert len(empty['providers']) == 3
    assert all(p['average'] is None and p['unanswered_share'] is None for p in empty['providers'])
    seed(client)
    # Put two providers on different days: a missing date is not a zero rating.
    with Session(client.app.state.engine) as db:
        for provider in ('wb', 'ozon', 'ym'):
            fact = db.get(Fact, provider + '-reviews')
            fact.day = datetime.now(timezone.utc).date()
            if provider == 'ozon':
                fact.category = 'answered'
                fact.raw = {'text': 'Ответили', 'answer': {'text': 'Спасибо'}}
        db.commit()
    data = client.get('/v3/feedback/insights').json()
    by = {p['provider']: p for p in data['providers']}
    assert by['ozon']['average'] == '2.00'
    assert by['ozon']['count'] == 1 and by['ozon']['unanswered_share'] == '0.00'
    assert by['ym']['unanswered'] == 1 and by['ym']['unanswered_share'] == '100.00'
    assert len(by['wb']['rating_trend']) >= 1
    assert sum(p['count'] for p in data['providers']) == sum(p['count'] for p in data['products'])


def test_photos_real_deadlines_and_unknown_deadlines(client):
    seed(client)
    with Session(client.app.state.engine) as db:
        db.add(WorkspaceProductDetail(tenant_id='test', sku_id='sku', photo_url='/photo.webp'))
        f = db.get(Fact, 'wb-reviews')
        f.raw = {**f.raw, 'answerDeadline': (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()}
        f = db.get(Fact, 'ozon-reviews')
        f.raw = {**f.raw, 'answerDeadline': (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()}
        db.commit()
    rows = client.get('/v3/feedback').json()['items']
    assert all(r['photo_url'] == '/photo.webp' for r in rows)
    ym = next(r for r in rows if r['id'] == 'fact:ym-reviews')
    assert ym['deadline'] is None and not ym['overdue']
    overdue = client.get('/v3/feedback?overdue=true').json()['items']
    assert [r['id'] for r in overdue] == ['fact:wb-reviews']
    pending = client.get('/v3/feedback?overdue=false').json()['items']
    assert [r['id'] for r in pending] == ['fact:ozon-reviews']


@pytest.mark.parametrize('role,visible', [('head', True), ('marketplace_manager', True), ('viewer', True), ('designer', False)])
def test_section_and_preferences_follow_reviews_permissions(client, role, visible):
    client.app.include_router(router)
    client.app.state.user['roles'] = [role]
    assert ('feedback' in client.get('/v3/me').json()['sections']) is visible
    value = Prefs(feedback={'provider': 'ym', 'rating': '2', 'kind': 'review', 'since': '2026-10-01', 'unanswered': True})
    response = client.put('/v3/me/prefs', json=value.model_dump(mode='json'))
    assert response.status_code == 200
    assert client.get('/v3/me').json()['prefs']['feedback'] == value.model_dump(mode='json')['feedback']
    assert client.get('/v3/feedback').status_code == (200 if visible else 403)
    assert client.put('/v3/me/prefs', json={'feedback': {'rating': '6'}}).status_code == 422


@pytest.mark.parametrize('provider', ['wb', 'ozon', 'ym'])
@pytest.mark.parametrize('kind', ['reviews', 'questions'])
def test_confirmed_reply_dry_run_and_retry_requires_new_action(client, provider, kind):
    seed(client)
    client.app.include_router(router)
    item = next(r for r in client.get('/v3/feedback').json()['items'] if r['id'] == f'fact:{provider}-{kind}')
    response = client.post('/v3/feedback/send', json={'items': [{'id': item['id'], 'version': item['version'], 'text': 'Спасибо за обращение!', 'confirmed': True}]})
    assert response.status_code == 201, response.text
    action = response.json()['items'][0]
    assert action['preview']['live_execution'] is False
    listed = next(row for row in client.get('/v3/actions').json()['items'] if row['id'] == action['id'])
    assert listed['preview']['live_execution'] is False
    confirmed = client.post('/v3/actions/' + action['id'] + '/confirm', json={'version': action['version'], 'reason': 'Проверен собственный ответ покупателю'})
    assert confirmed.status_code == 200, confirmed.text
    def forbidden(*args, **kwargs):
        raise AssertionError('Dry run must never construct a marketplace executor')
    with Session(client.app.state.engine) as db:
        assert mp_action_worker.step(db, provider, executor_factory=forbidden) == 'dry_run_ok'
    stored = client.get('/v3/actions/' + action['id']).json()
    assert stored['status'] == 'dry_run_ok'
    assert client.post('/v3/actions/' + action['id'] + '/confirm', json={'version': stored['version']}).status_code == 409
