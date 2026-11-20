"""Ozon source fields normalized to the existing marketplace fact contract."""
from ..connectors.http import ResponseError


def normalize(rows):
    for row in rows:
        identity, sku, text = row.get('id'), row.get('sku'), row.get('text')
        status = row.get('status')
        if not isinstance(identity, str) or not identity or not sku or not isinstance(text, str) or status not in ('NEW', 'VIEWED', 'PROCESSED'):
            raise ResponseError('invalid_ozon_review')
        # A processed status or a comment count does not prove a seller reply.
        # Preserve that distinction; only an actual answer text is an answer.
        yield {'id': identity, 'productValuation': row.get('rating'), 'text': text,
               'createdDate': row.get('published_at'), 'productDetails': {'nmId': str(sku)},
               'state': 'processed' if status == 'PROCESSED' else 'none',
               'ozonStatus': status,
               **{key: row[key] for key in ('photos_amount', 'videos_amount') if type(row.get(key)) is int and row[key] >= 0}}
