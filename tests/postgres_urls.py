"""Validate a disposable PostgreSQL URL before a test creates schemas or databases."""
import os
from pathlib import Path
import stat

from sqlalchemy.engine import make_url


def disposable_postgres_url(raw, *, transfer=False):
    url = make_url(raw)
    if url.drivername != 'postgresql+psycopg' or url.database not in {'postgres', 'foodautoteam_test'}:
        raise ValueError('An isolated PostgreSQL test database is required')

    if url.query:
        cluster_dir = os.getenv('NIGHTLY_TEST_CLUSTER_DIR')
        if cluster_dir:
            root = Path(cluster_dir)
            socket = root / 'sock'
            port = url.query.get('port')
            if (root.is_absolute() and url.host is None and url.port is None and url.password is None
                    and url.username == 'nightly' and url.database == 'postgres'
                    and set(url.query) == {'host', 'port'} and url.query['host'] == str(socket)
                    and isinstance(port, str) and port.isascii() and port.isdigit()
                    and 1024 <= int(port) <= 65535 and _private_socket(root, socket, port)):
                return url
        raise ValueError('A private Unix socket from the nightly PostgreSQL runner is required')

    if transfer and (url.host != '127.0.0.1' or url.username != 'foodautoteam_test'):
        raise ValueError('Disposable local test cluster required')
    from scripts.check_postgres_restore import test_url
    control = test_url(url.set(database='postgres').render_as_string(hide_password=False))
    return control.set(database=url.database)


def _private_socket(root, directory, port):
    try:
        sock = directory / f'.s.PGSQL.{port}'
        for path in (root, root / 'pgdata', directory):
            info = path.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
                return False
        if stat.S_IMODE(root.stat().st_mode) != 0o700 or root.resolve() != root:
            return False
        info = sock.lstat()
        if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.getuid():
            return False
        # Check the server's actual data directory, port, socket and empty TCP listener.
        pid_info = (root / 'pgdata/postmaster.pid').read_text(encoding='utf-8').splitlines()
        return pid_info[1:2] == [str(root / 'pgdata')] and pid_info[3:6] == [port, str(directory), '']
    except (OSError, ValueError):
        return False
