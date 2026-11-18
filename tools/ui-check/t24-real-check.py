"""T24 real check on the shared stand (real data, real Codex) through its public API only.

The shared stand runs the integration branch, which already has the T21 AI core but not the T24 routes,
so the two templates are built here with the T24 definitions (`ai_table_templates.TEMPLATES`, the same
columns, rules, examples, masking and scoping as `POST /v3/tables/from-template`) from the stand's own
sources, then «Проба на 5 строках» runs on the stand's real Codex worker and the answers are accepted.
At most one sample job (5 cells) per template: 10 real AI cells in total.

    STAND=http://127.0.0.1:13110 .venv/bin/python tools/ui-check/t24-real-check.py create|sample|show|accept
Passwords are read from ~/Foodautoteam-stand/accounts.env and never printed.
"""
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]
from apps.api.services import ai_table_templates as templates  # noqa: E402
from apps.api.services.ai_table_sync import GENERIC_ARTICLES, KEY, PLACEHOLDERS, spec  # noqa: E402
from apps.api.services.pii_scrubbing import scrub  # noqa: E402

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


def source_rows(c, key, since, until):
    items, cursor = [], None
    while True:
        params = {'limit': 500, 'since': str(since), 'until': str(until)}
        if cursor: params['cursor'] = cursor
        page = ok(c.get(f'/v3/tables/system:{key}/rows', params=params))
        items += page['items']; cursor = page['next_cursor']
        if not cursor: return items


def journal(c, since, until):
    seen, result = set(), []
    for flt in ({'kind': 'unclassified'}, {'review': 'true'}, *({'category': code} for code in GENERIC_ARTICLES)):
        offset = 0
        while True:
            page = ok(c.get('/v2/finance/cash-ledger', params={'since': str(since), 'until': str(until), 'offset': offset, **flt}))
            for item in page['items']:
                if item['id'] in seen or item.get('direction') != 'out' or item.get('planned'): continue
                seen.add(item['id']); result.append(item)
            if not page['has_more']: break
            offset += 15
    return result


def text(value, customer=False):
    if value in (None, ''): return None
    value = str(value)[:10000]
    return scrub(value).text[:10000] if customer else value


def build(c, template_id):
    existing = next((t for t in ok(c.get('/v3/tables'))['items'] if t['name'] == NAMES[template_id]), None)
    if existing: return existing
    template = templates.TEMPLATES[template_id]
    until = date.today(); since = until - timedelta(days=89)
    if template_id == 'reviews':
        cols = [(k, t, kind, extra) for k, t, kind, extra in spec('reviews')[5] if k != 'name']  # system rows carry no product name
        rows = [{KEY: r['id'], 'day': r['cells']['day'], 'code': r['cells']['code'], 'rating': None if r['cells']['rating'] is None else str(r['cells']['rating']),
                 'text': text(r['cells']['text'], True)} for r in source_rows(c, 'reviews', since, until)
                if (r['cells']['text'] or '').strip() not in ('', *PLACEHOLDERS)]  # binding.require = ['text']
        rows.sort(key=lambda r: (r['day'] or '', r[KEY]), reverse=True)  # newest first, as the sync orders new rows
        choices = None
    else:
        cols = spec('expenses_unassigned')[5]
        dictionary = ok(c.get('/v2/finance/cash-ledger/dictionary'))['categories']
        names = {item['code']: item['name'] for item in dictionary}
        rows = [{KEY: e['id'], 'day': e['paid_on'], 'amount': int(round(float(e['amount']) * 100)), 'counterparty': text(e.get('counterparty')),
                 'note': text(e.get('note')), 'label': text(e.get('category')), 'current': names.get(e.get('category_code'))}
                for e in journal(c, since, until)]
        choices = []
        for item in dictionary:
            if item['kind'] in ('marketplace_income', 'other_income', 'unclassified') or item['direction'] == 'in': continue
            if item['name'].strip().casefold() not in {n.casefold() for n in choices}: choices.append(item['name'].strip())
    table = ok(c.post('/v3/tables', json={'name': NAMES[template_id], 'description': template['outcome']}))
    position = 0
    columns = [{'key': KEY, 'title': 'Код в источнике', 'type': 'text', 'config': {'source_field': 'id'}, 'hidden': True}]
    columns += [{'key': k, 'title': t, 'type': kind, 'config': {'source_field': k, **extra}} for k, t, kind, extra in cols]
    for spec_ in template['ai']:
        config = dict(spec_['config'])
        if config.get('choices') == 'cash_categories': config['choices'] = choices
        columns.append({'key': spec_['key'], 'title': spec_['title'], 'type': 'ai', 'config': config, 'width': 220})
    for col in columns:
        ok(c.post(f"/v3/tables/{table['id']}/columns", json={**col, 'position': position})); position += 1
    for start in range(0, len(rows), 500):
        ok(c.post(f"/v3/tables/{table['id']}/rows", json={'rows': [{'cells': r} for r in rows[start:start + 500]]}))
    ok(c.post(f"/v3/tables/{table['id']}/views", json={'name': template['view']['name'], 'sorts': template['view'].get('sorts', []),
                                                         'hidden_columns': [KEY]}))
    print(json.dumps({'created': table['id'], 'rows': len(rows), 'choices': choices}, ensure_ascii=False))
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
