from apps.worker import cycle
from test_worker_cycle import worker_engine  # noqa:F401

def test_weekly_stage_error_isolated_and_sanitized(worker_engine,monkeypatch):
    def fail(_):raise RuntimeError('PRIVATE credentials test-only')
    monkeypatch.setattr(cycle,'forecast_quality_tick',fail)
    result=cycle.run_cycle(worker_engine)
    assert result['errors']=={'forecast_quality':'HANDLER_ERROR'} and result['delivery']['processed']==1
    assert 'PRIVATE' not in str(result)

def test_weekly_inner_batch_failure_sets_stage_health_without_stopping_other_handlers(worker_engine,monkeypatch):
    monkeypatch.setattr(cycle,'forecast_quality_tick',lambda _: {'failed':1,'error_codes':{'DOMAIN_VALIDATION':1},'created':0})
    result=cycle.run_cycle(worker_engine)
    assert result['forecast_quality']['failed']==1 and result['errors']=={'forecast_quality':'HANDLER_ERROR'}
    assert result['delivery']['processed']==1

def test_default_weekly_stage_has_no_jobs_and_no_external_effects(worker_engine):
    result=cycle.run_cycle(worker_engine)
    assert result['forecast_quality']['selected']==0 and result['forecast_quality']['external_writes']==0
    assert result['errors']=={}
