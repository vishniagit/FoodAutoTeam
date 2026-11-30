"""Verify T24 templates and samples through the platform API on the shared stand.

    STAND=http://127.0.0.1:13110 .venv/bin/python tools/ui-check/t24-real-check.py create|sample|show|accept
Passwords are read from ~/Foodautoteam-stand/accounts.env.
"""
import json
import os
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
import httpx

STAND = os.environ.get('STAND', 'http://127.0.0.1:13110')
NAMES = {'reviews': 'T24 · Отзывы: темы и тональность', 'expenses': 'T24 · Расходы: разнести по статьям'}
SAMPLE = {'reviews': 'topics', 'expenses': 'article'}


def secret(name):
    for line in (Path.home() / 'Foodautoteam-stand' / 'accounts.env').read_text().splitlines():
        if line.startswith(name + '='): return line.split('=', 1)[1].strip()
    raise SystemExit('нет ' + name)


def client():
    c = httpx.Client(base_url=STAND + '/api', headers={'Origin': STAND}, timeout=120)
    r = c.post('/auth/local/login', json={'login': 'stand-head', 'password': secret('STAND_HEAD_PASSWORD')})
    r.raise_for_status()
    return c


def ok(r):
    if r.status_code >= 400: raise SystemExit(f'{r.request.method} {r.request.url.path}: {r.status_code} {r.text[:500]}')
    return r.json()


def build(c, template_id):
    existing = next((table for table in ok(c.get('/v3/tables'))['items'] if table['name'] == NAMES[template_id]), None)
    if existing:
        return existing
    request_key = uuid5(NAMESPACE_URL, f't24-stand:{template_id}')
    table = ok(c.post('/v3/tables/from-template', json={
        'template': template_id, 'name': NAMES[template_id], 'request_key': str(request_key),
    }))
    print(json.dumps({'created': table['id']}, ensure_ascii=False))
    return table


def main(action, only=None):
    c = client()
    names = {k: n for k, n in NAMES.items() if only in (None, k)}
    tables = {k: build(c, k) for k in names} if action == 'create' else \
        {k: next(t for t in ok(c.get('/v3/tables'))['items'] if t['name'] == n) for k, n in names.items()}
    for key, table in tables.items():
        column = SAMPLE[key]
        if action == 'sample':
            body = {'column': column, 'scope': 'sample'}
            print(key, json.dumps(ok(c.post(f"/v3/tables/{table['id']}/ai-estimate", json=body)), ensure_ascii=False))
            print(key, 'queued', len(ok(c.post(f"/v3/tables/{table['id']}/ai-run", json=body))['items']))
        if action in ('show', 'accept'):
            runs = ok(c.get(f"/v3/tables/{table['id']}/ai-runs", params={'column': column, 'limit': 50}))['items']
            rows = {r['id']: r for r in ok(c.get(f"/v3/tables/{table['id']}/rows", params={'limit': 500}))['items']}
            for run in runs:
                cells = rows.get(run['row_id'], {}).get('cells', {})
                source = {k: cells.get(k) for k in ('text', 'rating', 'counterparty', 'note', 'label') if cells.get(k) is not None}
                print(key, run['status'], json.dumps(source, ensure_ascii=False)[:300], '→', json.dumps(run['output'], ensure_ascii=False), run['error'] or '')
            if action == 'accept':
                result = ok(c.post(f"/v3/tables/{table['id']}/ai-runs/accept", json={'filter': {'column': column}, 'decision': 'accepted'}))
                print(key, 'accepted', len(result['items']), 'conflicts', len(result['conflicts']), 'change', result['change_id'])
        print(key, STAND + '/tables/' + table['id'])


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'show', sys.argv[2] if len(sys.argv) > 2 else None)
