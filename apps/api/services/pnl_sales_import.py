"""Only the explicitly marked forecast sales row becomes a P&L budget suggestion."""
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from sqlalchemy import select
from ..calculation_models import CalculationImport, CalculationSourceRow
from .cash_import import normalize, cells, plan_periods, plan_layout, PLAN_MARKERS
from .opex import money


def sources(db, user):
    query = select(CalculationImport).where(CalculationImport.tenant_id == user['tenant_id'], CalculationImport.id.in_(
        select(CalculationSourceRow.import_id).where(CalculationSourceRow.tenant_id == user['tenant_id'], CalculationSourceRow.sheet == 'план затрат')))
    items=[{'id':row.id,'name':row.name} for row in db.scalars(query.order_by(CalculationImport.created_at.desc()).limit(30))]
    from .finance_sources import latest_valid_plan
    linked=latest_valid_plan(db,user)
    if linked:items.insert(0,{'id':'linked:'+linked['id'],'name':'Связанный план · '+str(linked['created_at'])[:10]})
    return {'items':items}


def saved_book(db, user, identity):
    if identity.startswith('linked:'):
        from .finance_sources import latest_valid_plan
        linked=latest_valid_plan(db,user)
        if not linked or 'linked:'+linked['id']!=identity:raise HTTPException(409,'Связанный план изменился; обновите список источников')
        return {'sheets':[sheet for sheet in linked['book']['sheets'] if normalize(sheet['name'])=='план затрат']},'Связанный план '+str(linked['created_at'])[:10]
    document = db.scalar(select(CalculationImport).where(CalculationImport.tenant_id == user['tenant_id'], CalculationImport.id == identity))
    if document is None: raise HTTPException(404, 'План не найден в организации')
    rows = []
    # Never expose other banking/payroll sheets from the saved document.
    for row in db.scalars(select(CalculationSourceRow).where(CalculationSourceRow.tenant_id == user['tenant_id'],
            CalculationSourceRow.import_id == identity, CalculationSourceRow.sheet == 'план затрат').order_by(CalculationSourceRow.source_line)):
        formulas = row.payload.get('formulas', {})
        rows.append({'r': row.source_line, 'cells': [{'cell': col+str(row.source_line), 'v': value,
            **({'formula': formulas[col+str(row.source_line)]} if col+str(row.source_line) in formulas else {})}
            for col, value in row.payload.get('raw', {}).items()]})
    return {'sheets': [{'name': 'план затрат', 'rows': rows}]}, document.name


def preview(book, month, name):
    sheets = [s for s in book['sheets'] if normalize(s['name']) == 'план затрат']
    if not sheets: return None
    sales = [(sheet, row) for sheet in sheets for row in sheet['rows']
             if normalize(cells(row).get(plan_layout(sheet)['article_column'], '')).startswith('общие продажи')]
    if len(sales) != 1:
        return {'file_name': name, 'rows': [], 'months': [], 'errors': ['Нужна одна строка «ОБЩИЕ ПРОДАЖИ факт/прогноз»']}
    sheet, row = sales[0]
    headers = {r['r']: r for r in sheet['rows']}
    if 1 not in headers or 2 not in headers:
        return {'file_name': name, 'rows': [], 'months': [], 'errors': ['Нет строк ФАКТ/ПРОГНОЗ и месяцев']}
    markers, values = cells(headers[1]), cells(row)
    periods = plan_periods(cells(headers[2])); months = []; skipped = []
    for column, (period, issue) in periods.items():
        if normalize(markers.get(column)) not in PLAN_MARKERS: continue
        if period is None:
            skipped.append({'column': column, 'code': issue}); continue
        error = None; value = None
        try:
            parsed = Decimal(str(values.get(column, '')).replace('\u00a0', '').replace(' ', '').replace(',', '.'))
            if not parsed.is_finite() or parsed < 0 or parsed.as_tuple().exponent < -2 or parsed >= Decimal('1e16'): raise ValueError()
            value = money(parsed)
        except (ValueError, InvalidOperation): error = 'Нет сохранённой числовой суммы; пересчитайте файл в Excel'
        note = f'План продаж · {name} · {sheet["name"]}!{column}{row["r"]}'
        months.append({'month': str(period)[:7], 'code': 'sales', 'label': 'Выручка', 'amount': value,
            'source_note': note, 'error': error, 'column': column, 'period_issue': issue,
            'cached_formula': any(c.get('cell') == column+str(row['r']) and ('formula' in c or 'f' in c) for c in row['cells'])})
    selected = [r for r in months if r['month'] == month]
    return {'file_name': name, 'target': 'budget', 'rows': selected, 'months': months, 'skipped_columns': skipped,
            'errors': [] if selected else ['Для выбранного месяца нет колонки «ПРОГНОЗ»']}
