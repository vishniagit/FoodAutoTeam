"""Atomic local PostgreSQL custom-format backup with a checksum manifest."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
from uuid import uuid4
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]


def backup():
    url = make_url(os.environ['DATABASE_URL'])
    if url.get_backend_name() != 'postgresql': raise ValueError('PostgreSQL DATABASE_URL required')
    directory = ROOT / 'artifacts/backups/postgresql'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    filename = directory / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid4().hex[:8] + '.dump')
    temporary = filename.with_suffix('.dump.partial')
    binary = ROOT / '.tools/postgresql/runtime/usr/lib/postgresql/18/bin'
    env = {key: value for key, value in os.environ.items() if not key.startswith('PG')}
    env.update(PGHOST=url.host or url.query.get('host', '127.0.0.1'), PGPORT=str(url.port or 5432),
               PGDATABASE=url.database, PGUSER=url.username, PGPASSWORD=url.password or '',
               PGCONNECT_TIMEOUT='10', LD_LIBRARY_PATH=str(ROOT / '.tools/postgresql/runtime/usr/lib/x86_64-linux-gnu'))
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600); os.close(fd)
    try:
        subprocess.run([str(binary / 'pg_dump'), '--format=custom', '--no-owner', '--no-acl', '--file', str(temporary)],
                       env=env, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=600)
        subprocess.run([str(binary / 'pg_restore'), '--list', str(temporary)], env=env, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
        digest = hashlib.sha256()
        with temporary.open('rb') as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b''): digest.update(block)
            os.fsync(stream.fileno())
        temporary.rename(filename)
        report = {'backup': str(filename.relative_to(ROOT)), 'database': url.database, 'bytes': filename.stat().st_size,
                  'sha256': digest.hexdigest(), 'created_at': datetime.now(timezone.utc).isoformat(),
                  'archive_readable': True, 'data_restored': False}
        fd = os.open(filename.with_suffix('.dump.json'), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, 'w') as stream: json.dump(report, stream, indent=2)
        # Keep the latest 14 successful archives; an incomplete backup never
        # removes previous ones. Off-server storage is configured separately.
        successful = sorted(directory.glob('*.dump'), key=lambda path: path.name, reverse=True)
        for old in successful[14:]:
            if old.with_suffix('.dump.json').is_file():
                old.unlink(); old.with_suffix('.dump.json').unlink()
        return report
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == '__main__':
    try:
        print(json.dumps(backup()))
    except Exception as error:
        print(json.dumps({'backup_failed': True, 'error_type': type(error).__name__}))
        raise SystemExit(1)
