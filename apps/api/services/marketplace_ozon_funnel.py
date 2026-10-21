"""Normalize comparable Ozon week periods before the shared funnel capture."""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from ..connectors.http import ResponseError
from ..connectors.ozon_analytics import METRICS


def normalize(rows, until):
    periods = {'selected': (until-timedelta(days=7), until-timedelta(days=1)),
               'past': (until-timedelta(days=14), until-timedelta(days=8))}
    seen, products = {}, {}
    for row in rows:
        dimensions, values = row.get('dimensions'), row.get('metrics')
        if row.get('_metrics') != list(METRICS) or not isinstance(dimensions, list) or len(dimensions) != 2 or any(not isinstance(item, dict) for item in dimensions) or not isinstance(values, list) or len(values) != 4:
            raise ResponseError('invalid_ozon_funnel_row')
        sku = str(dimensions[0].get('id') or '')
        try:
            day = date.fromisoformat(dimensions[1]['id'])
            nums = [Decimal(str(value)) for value in values]
            if not sku.isdecimal() or not all(value.is_finite() and value >= 0 for value in nums): raise ValueError()
            if any(value != value.to_integral_value() for value in nums[:3]): raise ValueError()
        except (KeyError, TypeError, ValueError, InvalidOperation):
            raise ResponseError('invalid_ozon_funnel_row') from None
        key = sku, day
        if key in seen:
            if seen[key] != nums: raise ResponseError('conflicting_funnel_pages')
            continue
        seen[key] = nums
        period = next((key for key, (start, end) in periods.items() if start <= day <= end), None)
        if period is None: raise ResponseError('funnel_day_outside_window')
        product = products.setdefault(sku, {'product': {'nmId': sku, 'title': str(dimensions[0].get('name') or '')},
                                           'statistic': {name: {'period': {'start': str(start), 'end': str(end)}, 'openCount': 0, 'cartCount': 0,
                                                                'orderCount': 0, 'orderSum': Decimal(0)} for name, (start, end) in periods.items()}})
        data = product['statistic'][period]
        for name, value in zip(('openCount', 'cartCount', 'orderCount', 'orderSum'), nums): data[name] += value
    for product in products.values():
        for values in product['statistic'].values():
            for key in ('openCount', 'cartCount', 'orderCount'): values[key] = int(values[key])
            values['orderSum'] = str(values['orderSum'])
        yield product
