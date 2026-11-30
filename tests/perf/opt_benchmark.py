"""Measure the OPT API through ASGI on a private PostgreSQL Unix socket."""
import argparse
from collections import Counter, defaultdict
import cProfile
from datetime import timedelta
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import re
import sys
from time import perf_counter

from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session

from apps.api.main import app
from apps.api.platform_snapshot_models import PlatformReadSnapshot
from apps.api.services import anomalies, platform_ops_cache, platform_snapshots, report_cache

ROUTES = {
    '/v3/insights/anomalies': '/v3/insights/anomalies',
    '/v3/products/{sku}': '/v3/products/opt-sku-1',
    '/v3/products/audit': '/v3/products/audit',
    '/v3/products/{sku}/audit': '/v3/products/opt-sku-1/audit',
    '/v3/myday': '/v3/myday',
    '/v3/products': '/v3/products',
    '/v3/supply/replenishment': '/v3/supply/replenishment',
    '/v3/feedback/insights': '/v3/feedback/insights',
    '/v3/supply/forecast': '/v3/supply/forecast',
    '/v3/jobs': '/v3/jobs',
}
RELATED = {'/v3/myday': 'pnl_month', '/v3/products/{sku}': 'product_economics'}


def normalize(value, *, root=True):
    # Wall clock times of measurement/publication and their refresh indicators
    # are transport metadata. Keep event dates, periods, amounts and all items.
    if isinstance(value, dict):
        return {key: normalize(item, root=False) for key, item in value.items()
                if not (root and key in {'computed_at', 'refreshing', 'as_of', 'generated_at'})}
    if isinstance(value, list):
        return [normalize(item, root=False) for item in value]
    return value


def digest(payload):
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def percentiles(values):
    from statistics import median
    return [round(median(values), 2), round(sorted(values)[ceil(len(values)*.95)-1], 2)]


def clear_caches(engine, keep=None):
    report_cache.clear()
    platform_ops_cache.clear()
    if hasattr(anomalies, '_CACHE'):  # Release 55 process-local cache.
        anomalies._CACHE.clear()
    with engine.begin() as db:
        db.execute(text("DELETE FROM platform_read_cache WHERE tenant_id = 'opt'"))
        db.execute(text("DELETE FROM platform_read_snapshots WHERE tenant_id = 'opt' AND kind != :keep"),
                   {'keep': keep or ''})


def prepare(client, engine, route):
    response = client.get(route)
    if response.status_code == 202:
        with Session(engine) as db:
            rows = db.execute(select(PlatformReadSnapshot.kind, PlatformReadSnapshot.key).where(
                PlatformReadSnapshot.tenant_id == 'opt', PlatformReadSnapshot.requested_at.is_not(None))).all()
        for kind, key in rows:
            assert platform_snapshots.refresh(engine, ('opt', kind, key))
        response = client.get(route)
    assert response.status_code == 200, (route, response.status_code, response.text[:500])
    return response


def measure(client, engine, case, count, directory, profile=False, related_warm=False):
    route = ROUTES[case]
    samples, running, queries = {}, [], defaultdict(list)
    sql_time = Counter()

    def before(conn, cursor, sql, params, context, many):
        if running:
            running.append((sql, perf_counter()))

    def after(conn, cursor, sql, params, context, many):
        if running:
            elapsed = (perf_counter() - running[-1][1]) * 1000
            sql_time[' '.join(sql.split())[:1800]] += elapsed

    def request():
        running[:] = [None]
        started = perf_counter()
        try:
            response = client.get(route)
            return response, (perf_counter()-started)*1000, len(running)-1
        finally:
            running.clear()

    event.listen(engine, 'before_cursor_execute', before)
    event.listen(engine, 'after_cursor_execute', after)
    try:
        phases = ['cold', 'warm']
        if related_warm and case in RELATED:
            phases.append('screen_cold')
        for phase in phases:
            if phase == 'warm':
                prepare(client, engine, route)
            elif phase == 'screen_cold':
                kind = RELATED[case]
                # Warm only the source snapshot using the same worker function
                # as production. Clear the screen on every subsequent request.
                with Session(engine) as db:
                    user = platform_snapshots.current_actor(db, 'local:opt-head', 'opt')
                    window = platform_snapshots.core.period(db=db, user=user)
                source_month = window.until.replace(day=1)
                if kind == 'pnl_month':
                    source_month -= timedelta(days=1)
                pk = platform_snapshots.enqueue(engine, user, kind, {'month': str(source_month)[:7]})
                with Session(engine) as db:
                    if db.get(PlatformReadSnapshot, pk).payload is None:
                        assert platform_snapshots.refresh(engine, pk)
            timings, statuses = [], Counter()
            for _ in range(count):
                if phase != 'warm':
                    clear_caches(engine, keep=RELATED[case] if phase == 'screen_cold' else None)
                response, ms, number = request()
                queued = case == '/v3/insights/anomalies' and 'anomalies' in platform_snapshots.BACKGROUND
                expected = 202 if queued and phase == 'cold' else 200
                assert response.status_code == expected, (route, response.status_code, response.text[:500])
                statuses[response.status_code] += 1
                timings.append(ms)
                queries[phase].append(number)
            samples[phase] = {'ms': percentiles(timings), 'sql': percentiles(queries[phase]), 'status': dict(statuses)}
        canonical = normalize(prepare(client, engine, route).json())
        if profile:
            # FastAPI sync handler runs in a worker thread. Instrument that
            # handler with a targeted profiler outside the recorded samples.
            from fastapi.routing import iter_route_contexts
            endpoint = next(ctx for ctx in iter_route_contexts(app.routes) if ctx.path == case).dependant
            original = endpoint.call
            profiler = cProfile.Profile()

            def profiled(*args, **kwargs):
                return profiler.runcall(original, *args, **kwargs)

            endpoint.call = profiled
            try:
                clear_caches(engine)
                client.get(route)
            finally:
                endpoint.call = original
            profiler.dump_stats(directory / (case.replace('/', '_') + '.prof'))
        return {'samples': samples, 'sha256': digest(canonical), 'json': canonical,
                'sql_profile': [[round(ms, 2), sql] for sql, ms in sql_time.most_common(12)]}
    finally:
        event.remove(engine, 'before_cursor_execute', before)
        event.remove(engine, 'after_cursor_execute', after)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path)
    parser.add_argument('--samples', type=int, default=20, choices=range(1, 101))
    parser.add_argument('--route', action='append', choices=ROUTES)
    parser.add_argument('--profile', action='store_true')
    parser.add_argument('--related-warm', action='store_true', help='also cold-test screens with ready upstream snapshots')
    parser.add_argument('--compare', type=Path)
    args = parser.parse_args()
    from os import environ
    from sqlalchemy.engine import make_url
    url = make_url(environ['DATABASE_URL'])
    socket = url.query.get('host', '')
    assert url.drivername == 'postgresql+psycopg' and not url.host and url.database == url.username == 'opt_perf'
    assert set(url.query) == {'host'}
    assert re.fullmatch(r'/tmp/codex-OPT-[a-zA-Z0-9_-]+/socket', socket)
    for key in list(environ):
        if key.startswith('PG'):
            del environ[key]
    directory = Path(socket).parent
    assert args.output.resolve().parent == directory.resolve()
    with TestClient(app, cookies={'slim_session': 'opt-local-perf'}) as client:
        engine = app.state.engine
        with engine.connect() as conn:
            assert Path(conn.scalar(text('SHOW data_directory'))).resolve() == directory.resolve() / 'data'
            assert conn.scalar(text('SHOW listen_addresses')) == ''
            assert conn.scalar(text("SELECT count(*) FROM skus WHERE tenant_id = 'opt'")) == 161
        baseline = json.loads(args.compare.read_text()) if args.compare else None
        results, matches = {}, True
        for case in args.route or ROUTES:
            row = results[case] = measure(client, engine, case, args.samples, directory, args.profile, args.related_warm)
            if baseline:
                row['matches_baseline'] = row['json'] == normalize(baseline[case]['json'])
                matches &= row['matches_baseline']
            print(case, row['samples'], row['sha256'], row.get('matches_baseline', ''), flush=True)
            args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if matches else 1


if __name__ == '__main__':
    sys.exit(main())
