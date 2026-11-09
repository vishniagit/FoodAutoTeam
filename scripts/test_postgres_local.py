"""Run PostgreSQL checks in a new owned cluster, then stop only that cluster.

No existing database URL is used. Binaries must already be available locally.
"""
import argparse
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
from uuid import uuid4


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--pg-bin', type=Path, required=True)
    parser.add_argument('--pg-share', type=Path)
    parser.add_argument('--library-path', type=Path)
    parser.add_argument('--test-timeout', type=int, default=600, choices=range(60, 7201), metavar='SECONDS')
    parser.add_argument('tests', nargs='*', default=[
        'tests/test_finance_mapping_frozen.py',
        'tests/test_finance_mapping_migration.py',
        'tests/test_finance_mapping_runtime.py',
        'tests/test_payout_reconciliation.py',
        'tests/test_payout_reconciliation_migration.py',
        'tests/test_process_raci.py',
        'tests/test_postgres.py',
    ])
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    binary = args.pg_bin.resolve()
    run = root / '.tools/postgresql/runs' / uuid4().hex
    run.mkdir(parents=True, mode=0o700)
    data = run / 'data'
    env = dict(os.environ)
    # Never inherit marketplace credentials or a production connection.
    for key in list(env):
        if key.startswith(('WB_', 'OZON_', 'PG')) or key in {
            'DATABASE_URL', 'DEMO_DATABASE_URL', 'TEST_DATABASE_URL',
            'MARKETPLACE_TENANT_ID', 'MARKETPLACE_REPORTS_DB',
        }:
            env.pop(key)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if args.library_path:
        env['LD_LIBRARY_PATH'] = str(args.library_path.resolve())
    password = secrets.token_urlsafe(32)
    password_file = run / 'password'
    password_file.write_text(password)
    password_file.chmod(0o600)
    username = 'foodautoteam_test'
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    report = {'owned_cluster': str(data.relative_to(root)), 'host': '127.0.0.1',
              'port': port, 'production_database_used': False, 'stopped': False}
    started = False

    def command(argv, log, timeout=600, check=True):
        with (run / log).open('w') as output:
            result = subprocess.run(argv, cwd=root, env=env, stdout=output,
                                    stderr=subprocess.STDOUT, timeout=timeout)
        if check and result.returncode:
            raise RuntimeError(f'{log} failed (exit {result.returncode}); see {run / log}')
        return result.returncode

    try:
        report['version'] = subprocess.check_output([str(binary / 'postgres'), '--version'], env=env, text=True).strip()
        initialize = [str(binary / 'initdb'), '-D', str(data), '-U', username,
                      '--pwfile', str(password_file), '--auth-host=scram-sha-256',
                      '--auth-local=scram-sha-256', '--no-locale', '--encoding=UTF8']
        if args.pg_share:
            initialize.extend(['-L', str(args.pg_share.resolve())])
        command(initialize, 'initdb.log', timeout=60)
        password_file.unlink()
        # Disable Unix sockets; listen on a random loopback port only.
        # Full metadata roundtrips lock every table/index in a single transaction.
        options = f"-h 127.0.0.1 -p {port} -k '' -c jit=off -c max_connections=30 -c max_locks_per_transaction=1024 -c statement_timeout=60000"
        command([str(binary / 'pg_ctl'), '-D', str(data), '-l', str(run / 'server.log'),
                 '-o', options, '-w', 'start'], 'start.log', timeout=60)
        started = True
        env['PGPASSWORD'] = password
        command([str(binary / 'createdb'), '-h', '127.0.0.1', '-p', str(port),
                 '-U', username, 'foodautoteam_test'], 'createdb.log', timeout=30)
        url = f'postgresql+psycopg://{username}:{password}@127.0.0.1:{port}/foodautoteam_test'
        env['TEST_DATABASE_URL'] = url
        env['DATABASE_URL'] = url
        env['DEMO_MODE'] = 'true'
        env['MARKETPLACE_REPORTS_DB'] = str(run / 'reports.db')
        print(f"Owned PostgreSQL started: {report['version']}; reports: {run}", flush=True)
        report['pytest_exit'] = command([sys.executable, '-m', 'pytest', '-q', '-rs',
            '--basetemp=' + str(run / 'pytest-tmp'),
            '--junitxml=' + str(run / 'pytest.xml'), *args.tests], 'pytest.log', timeout=args.test_timeout, check=False)
        report['roundtrip_exit'] = command([sys.executable, '-m', 'scripts.check_postgres_roundtrip'],
                                          'roundtrip.log', check=False)
        control_url = url.rsplit('/', 1)[0] + '/postgres'
        restore_env = dict(env, TEST_DATABASE_URL=control_url, PG_BIN=str(binary))
        with (run / 'restore.log').open('w') as output:
            restore = subprocess.run([sys.executable, '-m', 'scripts.check_postgres_restore'],
                cwd=root, env=restore_env, stdout=output, stderr=subprocess.STDOUT, timeout=600)
        report['restore_exit'] = restore.returncode
        import psycopg
        with psycopg.connect(host='127.0.0.1', port=port, user=username,
                             password=password, dbname='foodautoteam_test') as conn:
            with conn.cursor() as cursor:
                cursor.execute('SHOW data_directory')
                assert Path(cursor.fetchone()[0]).resolve() == data.resolve()
                cursor.execute("SELECT schema_name FROM information_schema.schemata WHERE schema_name NOT IN ('public','information_schema') AND schema_name NOT LIKE 'pg_%'")
                report['remaining_test_schemas'] = [row[0] for row in cursor.fetchall()]
                cursor.execute("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")
                report['public_tables'] = cursor.fetchone()[0]
        report['passed'] = not (report['pytest_exit'] or report['roundtrip_exit'] or report['restore_exit'] or
                                report['remaining_test_schemas'] or report['public_tables'])
    finally:
        password_file.unlink(missing_ok=True)
        # pg_ctl start can succeed immediately before an interrupt/timeout.
        if started or (data / 'postmaster.pid').exists():
            pid = (data / 'postmaster.pid').read_text().splitlines()
            if Path(pid[1]).resolve() != data.resolve():
                raise RuntimeError('Refusing to stop a cluster with a different data directory')
            command([str(binary / 'pg_ctl'), '-D', str(data), '-m', 'fast', '-w', 'stop'],
                    'stop.log', timeout=60)
            report['stopped'] = not (data / 'postmaster.pid').exists()
        (run / 'result.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report.get('passed') and report['stopped'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
