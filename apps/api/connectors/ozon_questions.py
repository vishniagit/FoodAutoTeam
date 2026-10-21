"""Read buyer questions without changing their status or sending replies."""
from datetime import timedelta
from .http import Method, ResponseError
from .ozon_readonly import cursor_page, read

# https://docs.ozon.ru/api/seller/#operation/QuestionList
# Official Seller swagger snapshot 2026-10-18: limit <=100, last_id/has_next.
# Direct docs refresh blocked by anti-bot on 2026-10-21; live read returned
# HTTP 403 on that date. Premium Plus / seller key access must be checked.
QUESTIONS = Method('ozon.questions', 'POST', '/v1/question/list', 'questions', write=False)


async def fetch(since, until, checkpoint, client):
    cursor = checkpoint.get('last_id', '')
    if not isinstance(cursor, str):
        raise ResponseError('invalid_questions_checkpoint')
    data = await read(client, QUESTIONS, {
        'limit': 100, 'last_id': cursor, 'sort_dir': 'ASC',
        'filter': {'status': 'ALL', 'date_from': f'{since}T00:00:00Z',
                   'date_to': f'{until + timedelta(days=1)}T00:00:00Z'},
    }, 'questions')
    return cursor_page(data, 'questions', cursor)
