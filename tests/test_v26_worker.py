from sqlalchemy import select, func
from sqlalchemy.orm import Session
from apps.api.models import Notification
from apps.api.digest_models import DigestSchedule, DigestDelivery
from apps.worker import cycle
from test_worker_cycle import worker_engine, sources


def test_digest_failure_rolls_back_its_rows_while_other_stages_commit_then_recovers(worker_engine, monkeypatch):
    with Session(worker_engine) as db:
        db.add(DigestSchedule(tenant_id='one', role='head', enabled=True, daily_enabled=True,
                              daily_minute=0, daily_weekdays_mask=127))
        db.commit()
    original = cycle.digest_tick
    def fail(engine):
        with Session(engine) as db:
            db.add(Notification(tenant_id='one', role='head', kind='digest.daily', object_ref='uncommitted', title='Synthetic rollback proof'))
            db.flush()
            raise RuntimeError('private token must never reach worker output')
    monkeypatch.setattr(cycle, 'digest_tick', fail)
    result = cycle.run_cycle(worker_engine)
    assert result['errors'] == {'digests': 'HANDLER_ERROR'}
    assert 'private token' not in str(result)
    with Session(worker_engine) as db:
        assert sources(db) == {'stock_low', 'token_expiring'}
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == 'digest.daily')) == 0
        assert db.scalar(select(func.count()).select_from(DigestDelivery)) == 0
    monkeypatch.setattr(cycle, 'digest_tick', original)
    assert cycle.run_cycle(worker_engine)['errors'] == {}
    assert cycle.run_cycle(worker_engine)['errors'] == {}
    with Session(worker_engine) as db:
        assert db.scalar(select(func.count()).select_from(DigestDelivery)) == 1
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == 'digest.daily')) == 1
