from sqlalchemy import create_engine, text
from apps.api.services import personal_delivery_worker as worker


def test_continuation_advances_only_after_atomic_commit(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "worker.db"}')
    with engine.begin() as connection:
        connection.execute(text('CREATE TABLE marker(value INTEGER NOT NULL)'))
    seen = []
    fail = [False]

    def tick(db, **continuation):
        seen.append(continuation)
        db.execute(text('INSERT INTO marker VALUES(1)'))
        if fail[0]:
            raise RuntimeError('Synthetic evidence failure')
        return {'next_policy_id': 'last-policy', 'resume_current_policy': True}

    monkeypatch.setattr(worker, 'tick', tick)
    worker.personal_delivery_tick(engine)
    fail[0] = True
    import pytest
    with pytest.raises(RuntimeError):
        worker.personal_delivery_tick(engine)
    fail[0] = False
    worker.personal_delivery_tick(engine)
    assert seen == [{}, {'resume_id': 'last-policy'}, {'resume_id': 'last-policy'}]
    with engine.connect() as connection:
        assert connection.scalar(text('SELECT COUNT(*) FROM marker')) == 2
    engine.dispose()


def test_completed_pass_resets_bookmark(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path / "empty.db"}')
    seen = []
    outcomes = iter([
        {'next_policy_id': 'page-end', 'resume_current_policy': False},
        {'next_policy_id': None, 'resume_current_policy': False},
        {'next_policy_id': None, 'resume_current_policy': False},
    ])

    def tick(db, **continuation):
        seen.append(continuation)
        return next(outcomes)

    monkeypatch.setattr(worker, 'tick', tick)
    for _ in range(3):
        worker.personal_delivery_tick(engine)
    assert seen == [{}, {'after_id': 'page-end'}, {}]
    engine.dispose()
