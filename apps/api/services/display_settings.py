"""Personal display choices over the company parameter snapshot."""
from fastapi import HTTPException

from ..platform_models import PlatformUserPrefs
from . import calc_settings
from .audit import log
from .team_assignment import lock_team

KEYS = tuple(key for key in calc_settings.PARAMETERS if key.startswith('display.'))


def preferences(row):
    stored = (row.prefs or {}).get('display') if row else None
    return stored if isinstance(stored, dict) else {}


def present(db, user):
    tenant = user['tenant_id']
    personal = preferences(db.get(PlatformUserPrefs, (tenant, user['id'])))
    parameters = []
    for key in KEYS:
        parameter = calc_settings.PARAMETERS[key]
        company = calc_settings.get(db, tenant, key)
        override = personal.get(key)
        if override not in parameter.options:
            override = None
        parameters.append({'key': key, 'label': parameter.label, 'options': parameter.options, 'company': company,
                           'personal': override, 'value': override if override is not None else company})
    return {'parameters': parameters}


def update(db, user, changes):
    for key, value in changes.items():
        if key not in KEYS:
            raise HTTPException(422, f'Неизвестная настройка отображения: {key}')
        if value is not None:
            calc_settings.normalize(key, value)
    tenant = user['tenant_id']
    lock_team(db, tenant)
    row = db.get(PlatformUserPrefs, (tenant, user['id']), populate_existing=True)
    previous = preferences(row)
    proposed = {key: value for key, value in (previous | changes).items() if value is not None}
    if proposed != previous:
        if row is None:
            row = PlatformUserPrefs(tenant_id=tenant, subject=user['id'], prefs={})
            db.add(row)
        row.prefs = dict(row.prefs or {}, display=proposed)
        log(db, user, 'platform.prefs.display_updated', {'before': previous, 'after': proposed})
    db.commit()
    return present(db, user)
