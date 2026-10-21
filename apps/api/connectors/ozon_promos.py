"""Read the Ozon promotion calendar; never join or change a promotion."""
from .http import Method, ResponseError
from .ozon_readonly import read

# https://docs.ozon.ru/api/seller/#operation/Promos
# Official swagger snapshot 2026-10-18: GET returns the complete result array;
# this method has no pagination arguments. Live read 2026-10-21: 5 actions,
# HTTP 200. Direct documentation refresh was blocked by the anti-bot.
PROMOS = Method('ozon.promos', 'GET', '/v1/actions', 'promos', write=False)


async def fetch(since, until, checkpoint, client):
    if checkpoint:
        raise ResponseError('invalid_promos_checkpoint')
    data = await read(client, PROMOS, {}, 'promos')
    rows = data.get('result') if isinstance(data, dict) else None
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ResponseError('unexpected_promos_schema')
    return rows, {'complete': True}, True
