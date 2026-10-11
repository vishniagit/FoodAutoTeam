"""Actual native PostgreSQL scheduled job concurrency and frozen source locks."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from sqlalchemy import text,select,func
from sqlalchemy.orm import Session
from sqlalchemy.exc import DatabaseError
from apps.api.forecast_quality_job_models import ForecastQualityJobDelivery
from apps.api.forecast_quality_models import ForecastQualityEvidence
from apps.api.models import Notification
from apps.api.services import forecast_quality_worker as worker
from apps.api.services.scoped_forecast import Scope
from test_forecast_quality_postgres import prepared,postgres  # noqa:F401
from test_forecast_quality_runtime import HEAD,AT,SCOPE

@pytest.fixture
def scheduled(prepared):
    worker.configure(prepared,HEAD,'onesku',Scope(**SCOPE),worker.JobConfig(version=0,manual_policy_version=1,auto_enabled=True,minute=0,source_note='Native test-only weekly schedule'))
    return prepared

def test_native_concurrent_weekly_scanners_atomically_create_one(scheduled):
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:worker.tick(scheduled,AT),range(2)))
    assert sum(r['created'] for r in results)==1
    with Session(scheduled) as db:
        assert db.scalar(select(func.count()).select_from(ForecastQualityJobDelivery))==1
        assert db.scalar(select(func.count()).select_from(ForecastQualityEvidence))==1
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind=='forecast.quality.weekly'))==1

def test_native_job_source_and_schedule_disable_writers_block_until_commit(scheduled,monkeypatch):
    original=worker.runtime.calculate;blocked=[]
    def writer(sql):
        try:
            with scheduled.begin() as db:
                db.execute(text("SET LOCAL lock_timeout='300ms'"));db.execute(text(sql))
        except DatabaseError as error:return getattr(error.orig,'sqlstate',None)
        return 'unexpected_success'
    def calculate(*args,**kwargs):
        result=original(*args,**kwargs)
        with ThreadPoolExecutor(max_workers=3) as pool:
            blocked.extend(pool.map(writer,["UPDATE sales_days SET units=99 WHERE tenant_id='one'",
                "UPDATE forecast_quality_policies SET enabled=false WHERE tenant_id='one'",
                "UPDATE forecast_quality_jobs SET auto_enabled=false WHERE tenant_id='one'"]))
        return result
    monkeypatch.setattr(worker.runtime,'calculate',calculate)
    result=worker.tick(scheduled,AT)
    assert result['created']==1 and result['failed']==0 and blocked==['55P03']*3

@pytest.mark.parametrize('verb',['UPDATE','DELETE'])
def test_native_delivery_immutable_guard_preserves_all_related_evidence(scheduled,verb):
    assert worker.tick(scheduled,AT)['created']==1
    with pytest.raises(DatabaseError,match='append-only'):
        with scheduled.begin() as db:
            db.execute(text("UPDATE skus SET stock=777 WHERE id='onesku'"))
            db.execute(text("UPDATE forecast_quality_job_deliveries SET sku_id='changed'" if verb=='UPDATE' else 'DELETE FROM forecast_quality_job_deliveries'))
    with scheduled.connect() as db:
        assert db.scalar(text("SELECT stock FROM skus WHERE id='onesku'"))==10
        assert db.scalar(text('SELECT COUNT(*) FROM forecast_quality_job_deliveries'))==1
