"""Read-only workbook reconciliation. A candidate is never a published cost."""
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU
from . import calculation_center as center
from .calculation_import import normalize, ERRORS
from .unit_cost_workbook import PREFERRED, header_key, cells_of, duplicate_codes


def number(value):
    try:
        result = Decimal(str(value).replace(',', '.').replace(' ', ''))
        return result if result.is_finite() else None
    except InvalidOperation: return None


def financial_checks(book, sheets):
    """Check the cached arithmetic, without executing spreadsheet formulas."""
    primary = next((s for s in sheets if header_key(s['name']) == PREFERRED), None)
    if not primary: return []
    sheet = next(s for s in book['sheets'] if s['name'] == primary['name'])
    rows = {r['r']: cells_of(r) for r in sheet['rows']}
    headers = rows[primary['header_line']]
    labels = {column: header_key(cell.get('v')) for column, cell in headers.items()}

    def find(prefix):
        return [column for column, label in labels.items() if label.startswith(prefix)]

    def first(prefix):
        return next(iter(find(prefix)), None)

    def value(row, column):
        return number(row.get(column, {}).get('v'))

    checks = []
    for source in primary['rows']:
        line, row = source['line'], rows[source['line']]

        def add(kind, message, **extra):
            checks.append({'kind': kind, 'sheet': sheet['name'], 'line': line, 'code': source['code'], 'message': message, **extra})

        freight = value(row, first('логистика до фф'))
        ads, fees, delivery = find('продвижение'), find('итого комисси'), find('доставка')
        commissions, acquiring = find('размещение товаров'), find('эквайринг')
        wb_ff = first('фф вб') or first('фф')
        for provider, price, profit, ff, index in [
            ('wb', first('цена на мп'), first('вал прибыль'), wb_ff, 0),
            ('ozon', first('цена озон мп'), first('вп итого'), first('фф озон'), 1),
        ]:
            if value(row, ff) is None:
                add('missing_fulfillment', f'{provider.upper()}: фулфилмент не заполнен; итог прибыли неполный.', provider=provider)
            if min(map(len, (ads, fees, delivery, commissions, acquiring)), default=0) <= index: continue
            ad, paid, p, result = (value(row, c) for c in (ads[index], fees[index], price, profit))
            parts = [value(row, c) for c in (commissions[index], acquiring[index], delivery[index])]
            parts.append(value(row, first('хранение')) if provider == 'wb' else value(row, first('последняя миля')))
            cost, fulfillment = number(source['cost']), value(row, ff)
            # Missing inputs remain missing: no zero substitution in this check.
            if all(v is not None for v in [ad, paid, p, result, cost, freight, fulfillment, *parts]):
                expected = p - cost - freight - fulfillment - paid
                if ad > 0 and abs(paid - sum(parts)) < Decimal('.0001') and abs(result - expected) < Decimal('.0001'):
                    add('ads_omitted', f'{provider.upper()}: указанная реклама не вычтена из прибыли.', provider=provider,
                        reported=center.math.amount(result), reviewed=center.math.amount(result - ad), cell=profit + str(line))
                label_rate = re.search(r'(\d+(?:[.,]\d+)?)\s*%', labels.get(ads[index], ''))
                if label_rate and p > 0 and abs(ad / p * 100 - number(label_rate[1])) > Decimal('.01'):
                    add('ads_rate', f'{provider.upper()}: ставка рекламы в заголовке расходится с рассчитанной суммой.', provider=provider)

    # Broken references may return a blank cache, then silently zero the allocation.
    for prefix in ('коммерческие затраты, %', 'админ затраты, %'):
        column = first(prefix)
        if not column: continue
        references = set()
        for source in primary['rows']:
            formula = rows[source['line']].get(column, {}).get('formula') or ''
            for col, line in re.findall(r'^\$?([A-Z]+)\$?(\d+)$', formula):
                if value(rows.get(int(line), {}), col) is None: references.add(col + line)
        if references:
            checks.append({'kind': 'overhead_reference', 'sheet': sheet['name'], 'line': primary['header_line'], 'code': '',
                'message': 'Распределение общих расходов ссылается на пустые или ошибочные ячейки: ' + ', '.join(sorted(references))})

    # Compare explicitly named bar bundles with standalone packs. Differences can
    # be assembly/packaging, so they are review questions, never replacement costs.
    flavors = ('апельсин', 'кокос', 'кранч', 'кофе и минд', 'вафли')
    component_prices = {}
    for flavor in flavors:
        matches = [r for r in primary['rows'] if header_key(r['name']).startswith('батончики ') and flavor in header_key(r['name'])]
        if len(matches) == 1: component_prices[flavor] = number(matches[0]['cost'])
    for source in primary['rows']:
        name = header_key(source['name'])
        if not name.startswith('набор батончиков '): continue
        total, complete = Decimal(0), True
        for part in name.removeprefix('набор батончиков ').split('+'):
            matches = [f for f in flavors if f in part]
            if len(matches) != 1 or component_prices.get(matches[0]) is None:
                complete = False; break
            quantity = re.match(r'\s*(\d+)', part)
            total += component_prices[matches[0]] * (int(quantity[1]) if quantity else 1)
        if complete and total != number(source['cost']):
            checks.append({'kind': 'bundle_components', 'sheet': sheet['name'], 'line': source['line'], 'code': source['code'],
                'reported': center.math.amount(number(source['cost'])), 'reviewed': center.math.amount(total),
                'message': 'Стоимость набора отличается от суммы отдельных компонентов; подтвердите сборку, упаковку и цены компонентов.'})
    return checks


def reconcile(db, user, book, sheets):
    center.allowed(user, 'finance.write'); center.whole_workspace(user)
    today = center.business_today(db, user['tenant_id'])
    skus = list(db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id']).order_by(SKU.code).limit(center.CAP + 1)))
    if len(skus) > center.CAP: raise HTTPException(422, 'Каталог превышает предел сопоставления')
    histories, sources = defaultdict(list), defaultdict(list)
    for row in center.costs_for(db, user['tenant_id'], [s.id for s in skus]): histories[row.sku_id].append(row)
    for sheet in sheets:
        conflicts = duplicate_codes(sheet['rows'])
        for row in sheet['rows']:
            if number(row['cost']) is not None and number(row['cost']) > 0:
                sources[row['code'].casefold()].append({**row, 'sheet': sheet['name'],
                    'conflict': row['code'].casefold() in conflicts, 'confirmed': False})
    # normalize also keeps historical 1C rows as evidence, without inventing a SKU link.
    normalized = normalize(book)
    selected = sheets[0]['name']
    missing, changed = [], []
    for sku in skus:
        if sku.status != 'active': continue
        current = center.dated_cost(histories[sku.id], today)
        cost = current.unit_cost if current else (sku.cost if sku.cost and sku.cost > 0 else None)
        candidates = sources.get(sku.code.casefold(), [])
        item = {'code': sku.code, 'name': sku.name, 'current': center.math.amount(cost, 6) if cost is not None else None,
                'candidates': candidates, 'state': 'missing' if cost is None else 'same'}
        preferred = [r for r in candidates if r['sheet'] == selected]
        if cost is None: missing.append(item)
        elif preferred and not any(r['conflict'] for r in preferred) and number(preferred[0]['cost']) != cost:
            changed.append({**item, 'state': 'changed'})
    codes = {sku.code.casefold() for sku in skus}
    unmatched = [r for r in sheets[0]['rows'] if r['code'].casefold() not in codes]
    errors = []
    for sheet in book['sheets']:
        counts = Counter(str(c.get('v')) for r in sheet['rows'] for c in r['cells'] if str(c.get('v')).startswith(ERRORS))
        if counts: errors.append({'sheet': sheet['name'], 'count': sum(counts.values()), 'errors': dict(counts)})
    return {'today': today.isoformat(), 'active': sum(s.status == 'active' for s in skus),
        'missing': missing, 'changed': changed, 'unmatched': unmatched, 'formula_errors': errors,
        'checks': financial_checks(book, sheets), 'source_rows': len(normalized), 'prices_confirmed': False,
        'note': 'Цены остаются кандидатами. Для подтверждения нужны комплектация, состав затрат, основание и дата действия.'}
