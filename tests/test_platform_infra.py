import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timedelta, timezone
import pytest
from scripts import backup_offsite, stand_refresh


def archive(directory, stamp='20261114T021542Z', content=b'synthetic archive'):
    path = directory / (stamp + '-1b395b7b.dump')
    path.write_bytes(content)
    path.with_suffix('.dump.json').write_text(json.dumps({'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()}))
    return path


def test_stand_target_is_fixed_and_never_accepts_source_target_or_non_postgres():
    target = stand_refresh.target_url('postgresql+psycopg://test:password@127.0.0.1:5433/slimteam')
    assert target.database == 'slimteam_stand' and target.port == 5433
    for raw in ('sqlite:///slimteam.db', 'postgresql://test@localhost/slimteam_stand',
                'postgresql://test@localhost/postgres', 'postgresql://test@localhost/slimteam?dbname=slimteam'):
        with pytest.raises(ValueError):
            stand_refresh.target_url(raw)


def test_dump_requires_completed_manifest_size_and_hash(tmp_path):
    first = archive(tmp_path)
    newer = archive(tmp_path, '20261115T021542Z')
    newer.with_suffix('.dump.json').unlink()
    assert stand_refresh.latest_dump(tmp_path) == first
    stand_refresh.verify_dump(first)
    first.write_bytes(b'tampered')
    with pytest.raises(ValueError):
        stand_refresh.verify_dump(first)


def test_stand_refuses_bad_archive_before_opening_any_database(tmp_path, monkeypatch):
    dump = archive(tmp_path)
    dump.write_bytes(b'bad')
    monkeypatch.setattr(stand_refresh, 'create_engine', lambda *args, **kwargs: pytest.fail('Must not connect'))
    with pytest.raises(ValueError):
        stand_refresh.refresh('postgresql://test@127.0.0.1/slimteam', dump, replace=True)


def test_sanitize_has_database_guard():
    class Connection:
        def scalar(self, statement):
            return 'slimteam'
        def execute(self, statement):
            pytest.fail('Production mutation attempted')
    with pytest.raises(ValueError):
        stand_refresh.sanitize(Connection())


def test_offsite_validates_filename_and_hash_before_ssh(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, 'run', lambda *args, **kwargs: pytest.fail('Unexpected network call'))
    dump = archive(tmp_path)
    dump.write_bytes(b'corrupted')
    with pytest.raises(ValueError):
        backup_offsite.copy_offsite(dump)
    with pytest.raises(ValueError):
        backup_offsite.copy_offsite(tmp_path / 'injected;command.dump')


def remote_publish(root, dump, monkeypatch):
    root.mkdir(exist_ok=True)
    (root / (dump.name + '.partial')).write_bytes(dump.read_bytes())
    (root / (dump.name + '.json.partial')).write_bytes(dump.with_suffix('.dump.json').read_bytes())
    monkeypatch.setattr(sys, 'argv', ['-', dump.name])
    exec(compile(backup_offsite.REMOTE.replace(backup_offsite.DIRECTORY, str(root)), '<offsite-retention>', 'exec'), {})


def test_offsite_retains_fourteen_daily_and_eight_weekly_and_uses_links(tmp_path, monkeypatch, capsys):
    root = tmp_path / 'remote'
    initial = datetime(2026, 8, 1, tzinfo=timezone.utc)
    for day in range(70):
        stamp = (initial + timedelta(days=day)).strftime('%Y%m%dT%H%M%SZ')
        remote_publish(root, archive(tmp_path, stamp), monkeypatch)
    daily = sorted((root / 'daily').glob('*.dump'))
    weekly = sorted((root / 'weekly').glob('*.dump'))
    assert len(daily) == 14 and len(weekly) == 8
    assert daily[-1].stat().st_ino == weekly[-1].stat().st_ino
    assert len(list((root / 'daily').glob('*.dump.json'))) == 14
    assert json.loads(capsys.readouterr().out.splitlines()[-1])['verified'] is True
    previous = {p: p.read_bytes() for p in daily + weekly}
    bad = archive(tmp_path, '20261114T021542Z')
    bad.with_suffix('.dump.json').write_text(json.dumps({'bytes': 1, 'sha256': 'invalid'}))
    with pytest.raises(SystemExit):
        remote_publish(root, bad, monkeypatch)
    assert all(path.read_bytes() == value for path, value in previous.items())


def test_platform_openapi_subset_has_only_needed_auth_and_referenced_models():
    from scripts.export_openapi import app, platform_schema, AUTH_PATHS
    schema = platform_schema(app.openapi())
    assert all(path.startswith('/v3/') or path in AUTH_PATHS for path in schema['paths'])
    assert '/auth/demo' not in schema['paths'] and '/v2/ai/jobs' not in schema['paths']
    assert '/auth/local/login' in schema['paths'] and '/auth/logout' in schema['paths']
    assert 'Me' in schema['components']['schemas'] and 'SKUCreate' not in schema['components']['schemas']
