"""Check Yandex Market connection and one data page, without database writes.

Usage: .venv/bin/python scripts/check_yandex_market.py [--sample]
"""
import argparse
import asyncio
from datetime import date, timedelta
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def load_settings():
    path = ROOT / '.env.marketplaces'
    if not path.exists(): return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line: continue
        key, value = line.split('=', 1)
        key = key.strip().removeprefix('export ')
        if key in ('YANDEX_API_TOKEN', 'YANDEX_BUSINESS_ID', 'YANDEX_CAMPAIGN_IDS'):
            os.environ.setdefault(key, value.strip().strip('\"\''))


async def check(sample=False):
    from apps.api.connectors.yandex_market import verify_connection, fetch
    from apps.api.connectors.http import ConnectorError
    from zoneinfo import ZoneInfo
    from datetime import datetime
    try:
        connection = await verify_connection()
        print(json.dumps({'ok': True, **connection}, ensure_ascii=False), flush=True)
        if sample:
            end = datetime.now(ZoneInfo('Europe/Moscow')).date()
            for kind in ('catalog', 'orders', 'stocks', 'prices'):
                checkpoint = {'business_id': connection['business_id'], 'campaigns': connection['campaigns'], 'cursor': ''}
                for _ in range(20):
                    values, checkpoint, done = await fetch(kind, end-timedelta(days=1), end, checkpoint)
                    if values or done: break
                else: raise RuntimeError('sample discovery limit')
                from apps.api.services.yandex_market import identity, integer, money
                for value in values:
                    if kind == 'catalog': identity(value.get('offer', {}).get('offerId'))
                    elif kind == 'prices':
                        price = value.get('price', {})
                        identity(value.get('offerId'))
                        if price.get('value') is not None: money(price['value'])
                    elif kind == 'orders':
                        identity(value.get('orderId'))
                        for item in value['items']:
                            identity(item.get('id')); identity(item.get('offerId')); integer(item.get('count'))
                    else:
                        identity(value.get('offerId'))
                        for stock in value['stocks']: integer(stock.get('count'), zero=True)
                print(json.dumps({'kind': kind, 'sample_rows': len(values), 'complete': done,
                    'fields': sorted(values[0]) if values else [],
                    'without_price': sum(value.get('price', {}).get('value') is None for value in values) if kind == 'prices' else None,
                    'stock_types': sorted({stock.get('type', '') for value in values for stock in value.get('stocks', [])}) if kind == 'stocks' else None}, ensure_ascii=False), flush=True)
        return 0
    except ConnectorError as error:
        print(json.dumps({'ok': False, 'error': error.code, 'http_status': error.status}, ensure_ascii=False))
        return 1


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--sample', action='store_true')
    options = args.parse_args()
    load_settings()
    raise SystemExit(asyncio.run(check(options.sample)))
