"""Questions in the shared fact format; a processed state is not an answer."""
from datetime import datetime
from ..connectors.http import ResponseError


def normalize(rows):
    for row in rows:
        identity, sku, text, status = row.get('id'), row.get('sku'), row.get('text'), row.get('status')
        if not isinstance(identity, str) or not identity or not sku or not isinstance(text, str) or status not in ('NEW', 'VIEWED', 'PROCESSED', 'UNPROCESSED'):
            raise ResponseError('invalid_ozon_question')
        try:
            created = datetime.fromisoformat(str(row.get('published_at')).replace('Z', '+00:00'))
            if created.tzinfo is None: raise ValueError()
        except ValueError:
            raise ResponseError('invalid_question_date') from None
        yield {'id': identity, 'text': text, 'createdDate': row.get('published_at'),
               'productDetails': {'nmId': str(sku)}, 'state': 'processed' if status == 'PROCESSED' else 'none',
               'ozonStatus': status}
