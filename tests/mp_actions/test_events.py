from types import SimpleNamespace
from datetime import timedelta
from sqlalchemy.orm import Session
from apps.api.ai_job_models import AIJob
from apps.api.marketplace_work_models import MarketplaceStream
from apps.api.models import Base, Notification, now
from apps.api.domains.platform_v3 import events
from .samples import body


def test_mp_action_sse_uses_tenant_and_designer_acl(client, engine, monkeypatch):
    Base.metadata.create_all(engine)
    start = now() - timedelta(seconds=1)
    price = client.post('/v3/actions', json=body()).json()['items'][0]
    card = client.post('/v3/actions', json=body('ym', 'card_update')).json()['items'][0]
    user = client.app.state.user
    monkeypatch.setattr(events, 'actor', lambda *args: user)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    rows = events.snapshot(request, start)
    assert {r[1] for r in rows if r[0] == 'mp_action'} == {price['id'], card['id']}
    assert all('payload' not in r[3] and 'request' not in r[3] for r in rows)
    user['roles'] = ['designer']
    assert [r[1] for r in events.snapshot(request, start) if r[0] == 'mp_action'] == [card['id']]
    user['tenant_id'] = 'other'
    assert not [r for r in events.snapshot(request, start) if r[0] == 'mp_action']
    user['tenant_id'], user['roles'] = 'demo', ['viewer']
    assert not [r for r in events.snapshot(request, start) if r[0] == 'mp_action']
