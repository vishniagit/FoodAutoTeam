"""Bounded, offline reader for the owner's unit_economics_v1 workbook.

Only cached numeric cells are evidence. Formulas are never evaluated locally.
Column positions are part of this versioned profile and validated before use.
"""
import re
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from zipfile import ZipFile, BadZipFile
from openpyxl import load_workbook
from .finance_sources_download import SourceDownloadError

PROFILE = 'unit_economics_v1'
SHEETS = ['юнит прогноз вбозон', 'Себес', 'ФФ', 'Комиссии WB']
MONTHS = {'янв': 1, 'фев': 2, 'мар': 3, 'апр': 4, 'май': 5, 'мая': 5, 'июн': 6, 'июл': 7,
          'авг': 8, 'сен': 9, 'окт': 10, 'ноя': 11, 'дек': 12}


def norm(value):
    return ' '.join(str(value or '').replace('\xa0', ' ').casefold().split())


def month_of(value):
    return next((n for s, n in MONTHS.items() if re.search(r'\b'+s, norm(value))), None)


def decimal(value):
    if value is None or isinstance(value, bool) or str(value).startswith(('#', '=')):
        return None
    try:
        v = Decimal(str(value).replace('\xa0', '').replace(' ', '').replace(',', '.'))
        return format(v.quantize(Decimal('.000001')), 'f') if v.is_finite() and 0 <= v <= 1000000000 else None
    except (InvalidOperation, ValueError):
        return None


def catalog_code(value):
    if value is None or not str(value).strip(): return ''
    try:
        v = Decimal(str(value).strip())
        return str(int(v)) if v.is_finite() and v > 0 and v == v.to_integral() else ''
    except InvalidOperation:
        return ''


def read(path):
    try:
        with ZipFile(path) as z:
            if len(z.infolist()) > 2000 or sum(i.file_size for i in z.infolist()) > 128*1024*1024:
                raise SourceDownloadError('source_too_large')
        book = load_workbook(path, read_only=True, data_only=True)
    except SourceDownloadError:
        raise
    except Exception:
        raise SourceDownloadError('invalid_workbook') from None
    try:
        if not all(name in book for name in SHEETS): raise SourceDownloadError('invalid_workbook')
        modified = book.properties.modified or book.properties.created
        if modified is None: raise SourceDownloadError('invalid_workbook')
        year = modified.year
        # An explicit year in a factual sheet is stronger than the file timestamp.
        explicit = {int(y) for name in book.sheetnames if norm(name).startswith('факт') for y in re.findall(r'20\d{2}', name)}
        if len(explicit) > 1: raise SourceDownloadError('invalid_workbook')
        has_explicit_year = bool(explicit)
        if explicit: year = explicit.pop()
        months = {month_of(name) for name in book.sheetnames if norm(name).startswith('факт')} - {None}
        if len(months) != 1: raise SourceDownloadError('invalid_workbook')
        factual_month = months.pop()
        rows = []
        for name in SHEETS:
            sheet = []
            for i, cells in enumerate(book[name].iter_rows(values_only=True), 1):
                if i > 20000 or len(cells) > 200: raise SourceDownloadError('source_too_large')
                sheet.append(list(cells))
            rows.append((name, sheet))
        result = {'profile': PROFILE, 'reader_version': 1, 'year': year, 'month': f'{year}-{factual_month:02d}',
                  'date_basis': {'modified': modified.isoformat(), 'factual_month': factual_month, 'explicit_year': has_explicit_year}, 'rows': []}
        for name, sheet in rows:
            header_line = {'Себес': 4, 'Комиссии WB': 2}.get(name, 1)
            if len(sheet) < header_line: raise SourceDownloadError('invalid_workbook')
            header = sheet[header_line-1]
            def cell(values, col): return values[col-1] if len(values) >= col else None
            def check(col, text):
                if text not in norm(cell(header, col)): raise SourceDownloadError('invalid_workbook')
            if name == SHEETS[0]:
                for col, token in {3:'старый артикул',15:'цена на мп',16:'цена покупателю',20:'себестоимость',25:'размещение',26:'хранение',
                    27:'эквайринг',28:'доставка',29:'продвижение',30:'комисси',32:'логистика',33:'фф',45:'озон',46:'цена покупателю',
                    47:'размещение',48:'эквайринг',49:'доставка',50:'мил',51:'продвижение',52:'комисси',55:'фф'}.items(): check(col, token)
            elif name == 'Себес': check(1, 'артикул'); check(2, 'code'); check(10, 'упаковка')
            elif name == 'ФФ': check(1, 'артикул'); check(3, 'норматив'); check(7, 'факт')
            else: check(1, 'артикул'); check(3, 'размещение'); check(4, 'эквайринг'); check(5, 'доставка')
            for line, values in enumerate(sheet[header_line:], header_line+1):
                get = lambda col: cell(values, col)
                article = str(get(3) or '').strip() if name == SHEETS[0] else str(get(1) or '').strip()
                code = catalog_code(get(2)) if name == SHEETS[0] else ''
                if name == SHEETS[0] and not code: continue
                if name == 'Себес' and not any(get(c) for c in (1, 2, 3)): continue
                if name != SHEETS[0] and (not any(v is not None for v in values) or norm(article).startswith(('итог', 'общий итог'))): continue
                errors = [{'column': i, 'code': str(v)} for i, v in enumerate(values, 1) if isinstance(v, str) and v.startswith(('#', '='))]
                common = {'article': article, 'onec_code': str(get(2) or '').strip() if name == 'Себес' else '',
                          'name': str(get(14) or '') if name == SHEETS[0] else str(get(3 if name == 'Себес' else 2) or ''),
                          'catalog_code': code, 'sheet': name, 'line': line, 'issues': errors}
                def emit(kind, data, required, period=None, provider=''):
                    relevant = [e for e in errors if e['column'] in required]
                    missing = [c for c in required if decimal(get(c)) is None]
                    result['rows'].append({**common, 'kind': kind, 'month': period or result['month'], 'provider': provider,
                        'values': data, 'valid': not relevant and not missing, 'missing_columns': missing})
                if name == SHEETS[0]:
                    for provider, cols in [('wb', {'price':15,'buyer_price':16,'unit_cost':20,'placement':25,'storage':26,'acquiring':27,
                        'delivery':28,'promotion':29,'commission_total':30,'freight':32,'fulfillment':33}),
                        ('ozon', {'price':45,'buyer_price':46,'unit_cost':20,'placement':47,'acquiring':48,'delivery':49,
                        'last_mile':50,'promotion':51,'commission_total':52,'freight':32,'fulfillment':55})]:
                        data = {k: decimal(get(c)) for k, c in cols.items()}
                        data['percent'] = {k: format(Decimal(data[k])*100/Decimal(data['price']), '.6f') if data[k] is not None and data['price'] and Decimal(data['price']) else None
                            for k in ('placement', 'acquiring', 'promotion', 'commission_total')}
                        data['promotion_in_commission'] = 'не включено' not in norm(cell(header, cols['promotion']))
                        emit('scenario', data, list(cols.values()), provider=provider)
                        result['rows'][-1]['valid'] &= data['price'] is not None and Decimal(data['price']) > 0
                elif name == 'Себес':
                    # Repeated month labels D:F are quantities, G:I are unit costs.
                    cost_columns = {month_of(cell(header, c)): c for c in range(7, 10) if month_of(cell(header, c))}
                    totals = [(c, month_of(h)) for c, h in enumerate(header, 1) if 'итого' in norm(h) and 'упаковк' in norm(h)]
                    if not totals: raise SourceDownloadError('invalid_workbook')
                    for total_col, month in totals:
                        if month not in cost_columns: raise SourceDownloadError('invalid_workbook')
                        base_col = cost_columns[month]
                        base, total, packaging = decimal(get(base_col)), decimal(get(total_col)), decimal(get(10))
                        # A missing packaging cell is not zero. An explicit total can
                        # prove the difference, including an explicit zero difference.
                        inferred = False
                        if packaging is None and get(10) is None and base is not None and total is not None and Decimal(total) >= Decimal(base):
                            packaging = format(Decimal(total)-Decimal(base), '.6f'); inferred = True
                        data = {'onec_cost': base, 'packaging': packaging, 'unit_cost': total, 'packaging_from_total': inferred}
                        emit('cost', data, [base_col, total_col], f'{year}-{month:02d}')
                        row = result['rows'][-1]
                        row['valid'] = row['valid'] and packaging is not None and not any(e['column'] == 10 for e in errors)
                        if base is not None and total is not None and packaging is not None:
                            row['valid'] &= abs(Decimal(base)+Decimal(packaging)-Decimal(total)) <= Decimal('.00001')
                elif name == 'ФФ':
                    emit('ff', {'normative': decimal(get(3)), 'actual': decimal(get(7))}, [3, 7])
                else:
                    emit('commission', {k: decimal(get(c)) for k, c in [('commission',3), ('acquiring',4), ('logistics',5)]}, [3, 4, 5])
        identities = Counter((r['kind'], norm(r['article']) or norm(r['name']), r['month'], r['provider']) for r in result['rows'])
        for row in result['rows']:
            if identities[row['kind'], norm(row['article']) or norm(row['name']), row['month'], row['provider']] > 1:
                row['valid'] = False; row['issues'].append({'code': 'duplicate_article'})
        return result
    except SourceDownloadError:
        raise
    except Exception:
        raise SourceDownloadError('invalid_workbook') from None
    finally:
        book.close()
