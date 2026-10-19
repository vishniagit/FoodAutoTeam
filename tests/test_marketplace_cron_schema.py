import json
from types import SimpleNamespace
import pytest
from apps.worker import marketplace_cron as cron


def test_pending_unrelated_migration_warns_and_capture_continues(monkeypatch, capsys):
    disposed = []
    engine = SimpleNamespace(dispose=lambda: disposed.append(True))
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    monkeypatch.setattr('sys.argv', ['marketplace_cron', 'tick'])
    monkeypatch.setattr(cron, 'create_engine', lambda *a, **k: engine)
    def pending(_):
        raise RuntimeError('Сначала выполните python -m alembic upgrade head')
    monkeypatch.setattr(cron, 'require_current_schema', pending)
    monkeypatch.setattr(cron.work, 'tick', lambda db: {'processed': 1})
    cron.main()
    output = capsys.readouterr()
    assert json.loads(output.out) == {'processed': 1}
    assert 'warning' in json.loads(output.err)
    assert disposed == [True]


def test_capture_database_failure_is_not_hidden_by_schema_warning(monkeypatch):
    disposed = []
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    monkeypatch.setattr('sys.argv', ['marketplace_cron', 'tick'])
    monkeypatch.setattr(cron, 'create_engine', lambda *a, **k: SimpleNamespace(dispose=lambda: disposed.append(True)))
    monkeypatch.setattr(cron, 'require_current_schema', lambda _: None)
    def broken(_):
        raise ValueError('Required capture column is missing')
    monkeypatch.setattr(cron.work, 'tick', broken)
    with pytest.raises(ValueError, match='Required capture column'):
        cron.main()
    assert disposed == [True]
