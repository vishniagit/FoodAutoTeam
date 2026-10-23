"""Durable one-off history never bypasses WB's active pagination or cooldown."""
from datetime import date, timedelta
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client
from test_marketplace_work import setup, capture
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceJob as Job, MarketplaceStream as Stream
from apps.api.services import marketplace_work as service


def test_history_is_idempotent_serial_and_preserves_the_existing_cursor(client, monkeypatch):
    account=setup(client,monkeypatch)['wb']
    active=capture(client,account,kind='finance')
    user={'id':'synthetic-owner','tenant_id':'demo','roles':['head']}
    with Session(app.state.engine) as db:
        job=db.get(Job,active);job.status='retry';job.checkpoint={'rrdId':123};job.pages=1
        deadline=now()+timedelta(hours=12);job.next_attempt_at=deadline
        db.get(Stream,job.stream_id).next_request_at=deadline
        ids=service.queue_finance_history(db,user,account['id'],date(2026,7,14),date(2026,9,20))
        assert len(ids)==3
        assert service.queue_finance_history(db,user,account['id'],date(2026,7,14),date(2026,9,20))==[]
        service.promote_scheduled_history(db);db.flush()
        assert all(db.get(Job,i).status=='scheduled' for i in ids)
        assert job.checkpoint=={'rrdId':123} and job.pages==1 and job.next_attempt_at==deadline
        job.status='done';db.flush()
        service.promote_scheduled_history(db);db.flush();db.expire_all()
        assert db.get(Job,ids[0]).status=='queued' and db.get(Job,ids[1]).status=='scheduled'
        assert service.instant(db.get(Job,ids[0]).next_attempt_at)>=service.instant(deadline)
        assert service.public_job(db.get(Job,ids[1]))['status']=='queued'
        assert service.public_job(db.get(Job,ids[1]))['waiting']
        assert [(db.get(Job,i).until-db.get(Job,i).since).days for i in ids]==[30,30,6]
        db.commit()
    assert service.claim_job(app.state.engine) is None


def test_history_cannot_queue_a_foreign_account(client,monkeypatch):
    account=setup(client,monkeypatch)['wb']
    with Session(app.state.engine) as db:
        with pytest.raises(ValueError):
            service.queue_finance_history(db,{'id':'other','tenant_id':'other','roles':['head']},account['id'],date(2026,7,14),date(2026,9,20))
        assert not list(db.scalars(select(Job).where(Job.tenant_id=='other')))
