"""Chart preferences and explicitly labelled client screen snapshots."""
from datetime import date, datetime, timezone
from fastapi import HTTPException
from ..models import now
from ..platform_models import PlatformUserPrefs
from .audit import log


def preferences(db, user, chart_id):
    from ..domains.platform_v3.charts import ChartPreferences
    row = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
    stored = (row.prefs or {}).get('charts') if row else None
    value = stored.get(chart_id) if isinstance(stored, dict) else None
    if not isinstance(value, dict):
        return None
    try:
        return ChartPreferences.model_validate(value)
    except ValueError:
        return None


def save_preferences(db, user, chart_id, body):
    from .team_assignment import lock_team
    lock_team(db, user['tenant_id'])
    row = db.get(PlatformUserPrefs, (user['tenant_id'], user['id']))
    if row is None:
        row = PlatformUserPrefs(tenant_id=user['tenant_id'], subject=user['id'], prefs={})
        db.add(row)
    prefs = dict(row.prefs or {})
    stored = prefs.get('charts')
    charts = dict(stored) if isinstance(stored, dict) else {}
    if chart_id not in charts and len(charts) >= 300:
        raise HTTPException(422, 'Сохранено слишком много графиков')
    value = body.model_dump(mode='json')
    charts[chart_id] = value
    row.prefs = {**prefs, 'charts': charts}
    row.updated_at = now()
    log(db, user, 'platform.chart.preferences.updated', {'chart_id': chart_id, 'settings': value})
    db.commit()
    return value


def export(db, body, user):
    from . import xlsx_export as xl
    if any(len(row) != len(body.columns) for row in body.rows):
        raise HTTPException(422, 'Число ячеек не совпадает с заголовками')
    book = xl.workbook()
    rows = []
    for values in body.rows:
        row = []
        for column, value in zip(body.columns, values):
            if column.kind == 'date' and value is not None:
                try:
                    value = date.fromisoformat(str(value))
                except ValueError:
                    raise HTTPException(422, 'Недопустимая дата') from None
            elif column.kind in ('number', 'money', 'percent') and value is not None:
                if not isinstance(value, (int, float)):
                    raise HTTPException(422, 'Числовая колонка содержит текст')
            row.append(value)
        rows.append(row)
    columns = list(range(len(body.columns)))
    xl.sheet(book, 'Данные графика', rows, columns, dict(enumerate(c.title for c in body.columns)),
             kinds={i: c.kind for i, c in enumerate(body.columns)})
    # These cells are supplied by the browser, so no server-source authenticity
    # is implied. Keep this statement outside user-controlled conditions.
    conditions = [('График', body.title), *[('На экране · ' + k, v) for k, v in body.conditions.items()],
                  ('Основание', 'Снимок экрана: данные переданы браузером, на сервере не пересчитаны')]
    period = body.conditions.get('Период', body.conditions.get('Период графика', 'текущее-состояние'))
    return xl.finish(db, user, book, xl.filename('графики', body.title + '-снимок-экрана', period), conditions,
                     action='platform.chart.exported', filters={'conditions': body.conditions, 'snapshot': True})
