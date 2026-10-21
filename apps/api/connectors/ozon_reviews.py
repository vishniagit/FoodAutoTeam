"""Ozon review list: reading never changes a review or its status."""
from datetime import timedelta
from .http import Method, ResponseError
from .ozon_readonly import cursor_page, read

# Official source: https://docs.ozon.ru/api/seller/#operation/ReviewListV2
# Seller swagger snapshot dated 2026-10-18; direct refresh 2026-10-21 blocked
# by the documentation anti-bot. Limit 20..100, opaque last_id + has_next.
# Live read 2026-10-21: HTTP 403; no successful capture or access is claimed.
REVIEWS = Method('ozon.reviews', 'POST', '/v2/review/list', 'reviews', write=False)
PAGE = 100


async def fetch(since, until, checkpoint, client):
    cursor = checkpoint.get('last_id', '')
    if not isinstance(cursor, str):
        raise ResponseError('invalid_reviews_checkpoint')
    data = await read(client, REVIEWS, {
        'limit': PAGE, 'last_id': cursor, 'sort_dir': 'ASC',
        'filters': {'status': 'ALL', 'published_from': f'{since}T00:00:00Z',
                    'published_to': f'{until + timedelta(days=1)}T00:00:00Z'},
    }, 'reviews')
    return cursor_page(data, 'reviews', cursor)
