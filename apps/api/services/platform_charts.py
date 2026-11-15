"""Chart preferences reuse platform_user_prefs; exports never query source data."""
import base64
from datetime import date, datetime, timezone
from io import BytesIO
from fastapi import HTTPException
from openpyxl import Workbook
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


def _text(cell, value):
    # Explicit strings also neutralize formulas beginning with =, +, -, @.
    cell.value = str(value)
    cell.data_type = 's'


def export(body, user):
    if any(len(row) != len(body.columns) for row in body.rows):
        raise HTTPException(422, 'Число ячеек не совпадает с заголовками')
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Данные графика'
    sheet.freeze_panes = 'B2'
    for i, column in enumerate(body.columns, 1):
        _text(sheet.cell(1, i), column.title)
    for r, values in enumerate(body.rows, 2):
        for c, (column, value) in enumerate(zip(body.columns, values), 1):
            cell = sheet.cell(r, c)
            if value is None:
                _text(cell, 'Нет данных')
            elif column.kind == 'date':
                try:
                    cell.value = date.fromisoformat(str(value))
                    cell.number_format = 'dd.mm.yyyy'
                except ValueError:
                    raise HTTPException(422, 'Недопустимая дата')
            elif column.kind in ('number', 'money', 'percent'):
                if not isinstance(value, (int, float)):
                    raise HTTPException(422, 'Числовая колонка содержит текст')
                cell.value = value
                cell.number_format = {'money': '# ##0.00" ₽"', 'percent': '0.00" %"', 'number': '# ##0.00'}[column.kind]
            else:
                _text(cell, value)
    conditions = workbook.create_sheet('Условия выгрузки')
    for r, (key, value) in enumerate([
        ('График', body.title), ('Автор', user['id']),
        ('Время UTC', datetime.now(timezone.utc).isoformat()),
        ('Основание', 'Показанные пользователю данные; пропуски не заменены нулём'),
        *body.conditions.items(),
    ], 1):
        _text(conditions.cell(r, 1), key)
        _text(conditions.cell(r, 2), value)
    for worksheet in workbook:
        for column in worksheet.columns:
            worksheet.column_dimensions[column[0].column_letter].width = 28
    output = BytesIO()
    workbook.save(output)
    return {'filename': 'График.xlsx', 'content_base64': base64.b64encode(output.getvalue()).decode()}
