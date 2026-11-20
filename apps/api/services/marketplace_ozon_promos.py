"""Normalize Ozon calendar fields without inventing warehouse stock counts."""
from datetime import datetime
from ..connectors.http import ResponseError


def integer(value):
    try:
        if isinstance(value, bool): raise ValueError()
        number = int(value)
        if number < 0 or number != value: raise ValueError()
        return number
    except (ValueError, TypeError, OverflowError):
        raise ResponseError('invalid_ozon_promo_count') from None


def normalize(rows):
    seen = {}
    for row in rows:
        identity = integer(row.get('id'))
        if not identity or not isinstance(row.get('title'), str) or not row['title']:
            raise ResponseError('invalid_ozon_promo')
        try:
            start = datetime.fromisoformat(str(row.get('date_start')).replace('Z', '+00:00'))
            end = datetime.fromisoformat(str(row.get('date_end')).replace('Z', '+00:00'))
            if start.tzinfo is None or end.tzinfo is None or end < start: raise ValueError()
        except ValueError:
            raise ResponseError('invalid_ozon_promo_date') from None
        if identity in seen:
            if seen[identity] != row: raise ResponseError('conflicting_promo_rows')
            continue
        seen[identity] = row
        yield {'id': identity, 'name': row['title'], 'description': str(row.get('description') or ''),
               'startDateTime': start.isoformat(), 'endDateTime': end.isoformat(),
               'inPromoActionTotal': integer(row.get('participating_products_count', 0)),
               'eligibleProductsCount': integer(row.get('potential_products_count', 0)),
               'exceptionProductsCount': integer(row.get('banned_products_count', 0)),
               'stockCountsAvailable': False, 'type': str(row.get('action_type') or ''),
               **({'items': row['items']} if isinstance(row.get('items'), list) else {})}
