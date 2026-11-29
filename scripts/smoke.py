"""Authenticated platform reads for release acceptance and snapshot warmup."""
import argparse
from datetime import datetime, timedelta
import os
import sys
from time import monotonic, sleep
from zoneinfo import ZoneInfo

import httpx

READS = (
    '/api/v3/myday', '/api/v3/sales/overview', '/api/v3/tables',
    '/api/notifications/inbox/summary', '/api/v3/settings/attention', '/api/v3/settings/roles',
    '/api/v3/new-products', '/api/v3/supply/orders', '/api/v3/jobs',
)
# Snapshot endpoints can return 503 after restart until the dedicated worker fills the cache.
WARMUP = (
    '/api/v3/myday', '/api/v3/sales/overview', '/api/v3/new-products',
    '/api/v3/pnl?months={month}', '/api/v3/finance/structure?period={month}',
    '/api/v3/finance/unit?month={month}',
)


def previous_month():
    until = datetime.now(ZoneInfo('Europe/Moscow')).date().replace(day=1) - timedelta(days=1)
    return {'since': until.replace(day=1).isoformat(), 'until': until.isoformat()}


def get_status(client, path, remaining=15):
    response = client.get(path, timeout=min(15, remaining))
    print(f'{response.status_code} GET {path}', flush=True)
    return response


def warmup(client, paths, deadline):
    pending = list(paths)
    while pending:
        for path in list(pending):
            remaining = deadline - monotonic()
            if remaining <= 0:
                return False
            status = get_status(client, path, remaining).status_code
            if status == 200:
                pending.remove(path)
            elif status != 503:
                return False
        if pending:
            sleep(max(0, min(5, deadline - monotonic())))
    return True


def smoke(client, read_only=False):
    month = previous_month()
    pnl = f"/api/v3/pnl?months={month['since'][:7]}"
    good = True
    sales = {}
    for path in (*READS, pnl):
        response = get_status(client, path)
        if response.status_code == 200:
            payload = response.json()
            good &= isinstance(payload, (dict, list))
            if path == '/api/v3/sales/overview':
                sales = payload
        elif not read_only and response.status_code == 503 and any(
                path.split('?')[0] == pending.split('?')[0] for pending in WARMUP):
            print('Снимок ожидает прогрева.')
        else:
            good = False
    if read_only or not good:
        return good

    def explain(body):
        response = client.post('/api/v3/explain', json=body)
        print(f"{response.status_code} POST /api/v3/explain ({body['source']})")
        return response.json() if response.status_code == 200 else None

    requests = (
        {'source': 'pnl', 'metric': 'before_tax', 'period': month, 'compare': 'previous_period'},
        {'source': 'pnl', 'metric': 'before_tax', 'period': month,
         'path': [{'dimension': 'article', 'key': 'company_opex'}]},
        {'source': 'cashflow', 'metric': 'expense_total', 'period': month,
         'compare': 'previous_period', 'filters': {'view': 'expenses'}},
    )
    for body in requests:
        checked = explain(body)
        good &= isinstance(checked, dict) and 'value' in checked
    if sales:
        period = {key: sales['period'][key] for key in ('since', 'until')}
        checked = explain({'source': 'sales_summary', 'metric': 'revenue', 'period': period,
                           'compare': 'previous_period', 'filters': {'filters': {}}})
        good &= isinstance(checked, dict) and checked.get('value') == sales['current']['revenue']['value']
    return good


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument('--read-only', action='store_true', help='Выполнить только GET после входа')
    modes.add_argument('--warmup', action='store_true', help='Дождаться готовности снимков')
    parser.add_argument('--base', default='https://platform.slimteam.ru')
    args = parser.parse_args()
    deadline = monotonic() + 300
    try:
        with httpx.Client(base_url=args.base, headers={'origin': args.base}, timeout=15, trust_env=False) as client:
            response = client.post('/api/auth/local/login', json={
                'login': os.environ['UI_CHECK_LOGIN'], 'password': os.environ['UI_CHECK_PASSWORD'],
            })
            print(f'{response.status_code} POST /api/auth/local/login', flush=True)
            if response.status_code != 200:
                return 1
            if args.warmup:
                month = previous_month()['since'][:7]
                passed = warmup(client, (path.format(month=month) for path in WARMUP), deadline)
            else:
                passed = smoke(client, args.read_only)
            if not passed:
                print('Проверка платформы не пройдена.', file=sys.stderr)
            return 0 if passed else 1
    except (httpx.HTTPError, LookupError, ValueError, TypeError) as error:
        print(f'Смоук прерван ({type(error).__name__}).', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
