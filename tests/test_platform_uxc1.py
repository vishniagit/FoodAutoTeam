from sqlalchemy.orm import Session

from apps.api.models import Audit
from test_api import client, login


def test_marketplace_write_flag_uses_the_server_setting(client, monkeypatch):
    assert client.get('/v3/me').status_code == 401
    login(client, 'marketplace_manager')
    monkeypatch.delenv('AUTOPILOT_LIVE_WRITES', raising=False)
    assert client.get('/v3/me').json()['live_writes'] is False
    monkeypatch.setenv('AUTOPILOT_LIVE_WRITES', 'true')
    assert client.get('/v3/me').json()['live_writes'] is True


def test_audit_describes_known_and_unknown_changes(client):
    login(client)
    with Session(client.app.state.engine) as db:
        db.add_all([
            Audit(tenant_id='demo', actor='local:inactive', action='platform.prefs.updated', detail={}),
            Audit(tenant_id='demo', actor='local:inactive', action='internal.unknown', detail={'id': 'technical-id'}),
        ])
        db.commit()
    audit = client.get('/v3/settings/audit')
    assert audit.status_code == 200
    entries = {item['action']: item for item in audit.json()['items']}
    assert entries['platform.prefs.updated']['text'] == 'Изменены настройки отображения'
    assert entries['internal.unknown']['text'] == 'Служебное изменение'
    assert entries['internal.unknown']['who'] == 'Сотрудник'
    assert entries['internal.unknown']['facts'] == []
