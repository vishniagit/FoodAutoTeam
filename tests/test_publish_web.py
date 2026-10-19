import json
import pytest
from scripts import publish_web as publish


def setup_release(tmp_path, monkeypatch):
    base = tmp_path / '.tools/public-demo'
    live, candidate = base / 'release', base / 'candidate-test'
    for directory, build in [(live, 'old'), (candidate, 'new')]:
        web = directory / 'apps/web'
        (web / '.next/standalone/apps/web/.next/static').mkdir(parents=True)
        (web / '.next/BUILD_ID').write_text(build)
    bundle = candidate / 'apps/web/.next/standalone/apps/web'
    (bundle / 'server.js').touch()
    vendor = bundle / 'public/vendor/photocraft'
    vendor.mkdir(parents=True)
    (vendor / 'index.html').touch()
    (candidate / 'release-verification.json').write_text(json.dumps({'build': 'new', 'commit': 'abc', 'previous_build': 'old', 'passed': True, 'browser_cases': 4}))
    journal = tmp_path / 'deploy/slimteam-demo/README.md'
    journal.parent.mkdir(parents=True)
    journal.write_text('Existing release history\n')
    monkeypatch.setattr(publish, 'ROOT', tmp_path)
    monkeypatch.setattr(publish, 'BASE', base)
    monkeypatch.setattr(publish.subprocess, 'run', lambda *a, **k: None)
    monkeypatch.setattr(publish, 'service', lambda *a: None)
    monkeypatch.setattr('sys.argv', ['publish_web', str(candidate)])
    return live, candidate, journal


def test_publication_keeps_backup_assets_and_appends_journal(tmp_path, monkeypatch):
    live, candidate, journal = setup_release(tmp_path, monkeypatch)
    (live / 'apps/web/.next/standalone/apps/web/.next/static/old.js').write_text('old asset')
    monkeypatch.setattr(publish, 'healthy', lambda _: True)
    publish.main()
    assert (live / 'apps/web/.next/BUILD_ID').read_text() == 'new'
    assert (live.parent / 'release-before-test/apps/web/.next/BUILD_ID').read_text() == 'old'
    assert (live / 'apps/web/.next/standalone/apps/web/.next/static/old.js').is_file()
    assert '| `new` | `abc` | `release-before-test` |' in journal.read_text()
    assert journal.read_text().startswith('Existing release history')


def test_failed_health_restores_previous_web_and_records_rollback(tmp_path, monkeypatch):
    live, candidate, journal = setup_release(tmp_path, monkeypatch)
    monkeypatch.setattr(publish, 'healthy', lambda build: build == 'old')
    with pytest.raises(RuntimeError, match='health checks'):
        publish.main()
    assert (live / 'apps/web/.next/BUILD_ID').read_text() == 'old'
    assert (candidate / 'apps/web/.next/BUILD_ID').read_text() == 'new'
    assert 'прежний web восстановлен' in journal.read_text()
