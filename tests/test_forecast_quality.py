from dataclasses import replace
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import pytest
from apps.api.services import forecast_quality as quality
from apps.api.services.scoped_forecast import Scope

AT=datetime(2026,10,6,12,tzinfo=timezone.utc)
CTX=quality.Context('tenant','sku',Scope('WB','ручной-кабинет'),'Europe/Moscow',AT)
POLICY=quality.Policy(1,'Ручной порог регламента',True,Decimal('30'),5)
START=date(2026,9,28)

def saved(predicted=Decimal('10'),**changes):
    item=quality.SavedWeek('tenant','sku',CTX.scope,CTX.timezone,'frozen-id','a'*64,datetime(2026,9,27,20,59,tzinfo=timezone.utc),START,tuple(quality.Prediction(START+timedelta(days=i),predicted) for i in range(7)))
    return replace(item,**changes)

def actual(units=10,**changes):
    item=quality.ActualSource('tenant','sku',CTX.scope,CTX.timezone,'b'*64,tuple(quality.Actual(START+timedelta(days=i),units) for i in range(7)))
    return replace(item,**changes)

def backtest(predicted=Decimal('10'),**changes):
    item=quality.SavedBacktest('tenant','sku',CTX.scope,CTX.timezone,'backtest-id','c'*64,AT,'rolling_origin_prior_facts_only',tuple(quality.BacktestRow(START+timedelta(days=i),10,predicted,START+timedelta(days=i)) for i in range(7)))
    return replace(item,**changes)

@pytest.mark.parametrize('predicted,expected',[('13',False),('13.000001',True),('7',False),('6.999999',True)])
def test_strict_exact_threshold_both_directions(predicted,expected):
    report=quality.evaluate_week(CTX,POLICY,saved(Decimal(predicted)),actual())
    assert report['weekly_unreliable'] is expected and report['threshold_exceeded'] is expected
    assert report['basis']=='saved_pre_week_forecast_vs_registered_actual' and report['sample_count']==7
    assert report['state']==('unreliable' if expected else 'within_threshold')


def test_closed_tenant_business_week_monday_sunday_year_boundary_and_timezone():
    instant=datetime(2026,1,4,21,tzinfo=timezone.utc)
    assert quality.closed_week(replace(CTX,as_of=instant))==(date(2025,12,29),date(2026,1,4))
    assert quality.closed_week(replace(CTX,as_of=instant,timezone='UTC'))==(date(2025,12,22),date(2025,12,28))
    assert quality.closed_week(replace(CTX,as_of=instant-timedelta(microseconds=1)))==(date(2025,12,22),date(2025,12,28))


def test_forecast_saved_at_local_week_start_is_not_prior_frozen_evidence():
    boundary=datetime(2026,9,27,21,tzinfo=timezone.utc)
    valid=quality.evaluate_week(CTX,POLICY,saved(saved_at=boundary-timedelta(microseconds=1)),actual())
    invalid=quality.evaluate_week(CTX,POLICY,saved(saved_at=boundary),actual())
    assert valid['weekly_unreliable'] is False
    assert invalid['weekly_unreliable'] is None and invalid['mape_pct'] is None and 'forecast_not_frozen_before_week' in invalid['reasons']


def test_missing_unsaved_sources_never_false_or_zero_quality():
    result=quality.evaluate_week(CTX,POLICY,None,None)
    assert result['weekly_unreliable'] is None and result['mape_pct'] is None and result['mae_units'] is None
    assert result['sample_count']==0 and len(result['missing_dates'])==7
    assert 'saved_pre_week_forecast_missing' in result['reasons'] and 'actual_source_missing' in result['reasons']


def test_zero_actual_mape_undefined_but_mae_nonzero():
    report=quality.evaluate_week(CTX,POLICY,saved(),actual(0))
    assert report['mape_pct'] is None and report['mae_units']=='10.000000'
    assert report['zero_actual_count']==7 and report['mape_sample_count']==0 and report['weekly_unreliable'] is None
    assert 'zero_actual_mape_undefined' in report['reasons']


def test_partial_positive_samples_explicit_denominator_and_minimum():
    rows=tuple(quality.Actual(START+timedelta(days=i),0 if i<3 else 10) for i in range(7))
    result=quality.evaluate_week(CTX,POLICY,saved(),actual(rows=rows))
    assert result['mape_pct']=='0.000000' and result['zero_actual_count']==3 and result['sample_count']==7 and result['mape_sample_count']==4
    assert result['weekly_unreliable'] is None
    result=quality.evaluate_week(CTX,replace(POLICY,min_samples=4),saved(),actual(rows=rows))
    assert result['weekly_unreliable'] is False


def test_missing_unknown_and_censored_dates_cannot_be_repaired_by_manual_adjustment():
    rows=list(actual().rows);rows[0]=replace(rows[0],known=False);rows[1]=replace(rows[1],censored=True)
    result=quality.evaluate_week(CTX,replace(POLICY,min_samples=1),saved(manual_adjustment=True),actual(rows=tuple(rows)))
    assert result['weekly_unreliable'] is None and result['sample_count']==5
    assert result['missing_dates']==[START.isoformat()] and result['censored_dates']==[(START+timedelta(days=1)).isoformat()]
    assert result['manual_adjustment'] is True and result['mape_pct']=='0.000000'

@pytest.mark.parametrize('side,field',[('forecast','source_current'),('forecast','source_complete'),('actual','source_current'),('actual','source_complete')])
def test_stale_incomplete_sources_have_no_metric_or_reliable_flag(side,field):
    a=saved();b=actual()
    if side=='forecast':a=replace(a,**{field:False})
    else:b=replace(b,**{field:False})
    result=quality.evaluate_week(CTX,POLICY,a,b)
    assert result['weekly_unreliable'] is None and result['mape_pct'] is None

@pytest.mark.parametrize('field,value',[('tenant_id','foreign'),('sku_id','other')])
def test_source_ownership_is_fail_closed_not_output_foreign_rows(field,value):
    with pytest.raises(ValueError,match='ownership'):quality.evaluate_week(CTX,POLICY,saved(**{field:value}),actual())
    with pytest.raises(ValueError,match='ownership'):quality.evaluate_backtest(CTX,POLICY,backtest(**{field:value}))


def test_exact_scope_mismatch_drops_rows_and_never_pools_accounts():
    result=quality.evaluate_week(CTX,POLICY,saved(scope=Scope('Ozon','other')),actual())
    assert result['weekly_unreliable'] is None and result['source']=={} and result['mape_pct'] is None
    result=quality.evaluate_backtest(CTX,POLICY,backtest(scope=Scope('WB','other')))
    assert result['source']=={} and result['weekly_unreliable'] is None


def test_disabled_default_has_descriptive_metrics_without_active_flag():
    default=quality.Policy(1,'Ручной источник')
    result=quality.evaluate_week(CTX,default,saved(Decimal('20')),actual())
    assert result['state']=='disabled' and result['mape_pct']=='100.000000'
    assert result['threshold_exceeded'] is None and result['weekly_unreliable'] is None and not result['automation_active']


def test_backtest_label_is_separate_and_never_emits_weekly_unreliable():
    result=quality.evaluate_backtest(CTX,POLICY,backtest(Decimal('20')))
    assert result['mape_pct']=='100.000000' and result['threshold_exceeded'] is True
    assert result['weekly_unreliable'] is None and result['state']=='backtest_evaluated'
    assert result['basis']=='saved_rolling_origin_backtest'


def test_backtest_in_sample_future_training_and_future_save_prohibited():
    with pytest.raises(ValueError,match='In-sample'):quality.evaluate_backtest(CTX,POLICY,backtest(basis='in_sample'))
    rows=list(backtest().rows);rows[0]=replace(rows[0],training_until_exclusive=START+timedelta(days=1))
    with pytest.raises(ValueError,match='future training'):quality.evaluate_backtest(CTX,POLICY,backtest(rows=tuple(rows)))
    result=quality.evaluate_backtest(CTX,POLICY,backtest(saved_at=AT+timedelta(seconds=1)))
    assert result['mape_pct'] is None and result['threshold_exceeded'] is None


def test_replay_hash_canonical_row_order_exact_scope_policy_and_source_changes():
    first=quality.evaluate_week(CTX,POLICY,saved(),actual())
    reordered=quality.evaluate_week(CTX,POLICY,saved(predictions=tuple(reversed(saved().predictions))),actual(rows=tuple(reversed(actual().rows))))
    assert first==reordered
    assert quality.evaluate_week(replace(CTX,as_of=AT+timedelta(hours=1)),POLICY,saved(),actual())['evidence_hash']==first['evidence_hash']
    assert quality.evaluate_week(CTX,replace(POLICY,version=2),saved(),actual())['evidence_hash']!=first['evidence_hash']
    assert quality.evaluate_week(CTX,POLICY,saved(source_hash='d'*64),actual())['evidence_hash']!=first['evidence_hash']

@pytest.mark.parametrize('value',[1.5,True,Decimal('NaN'),Decimal('Infinity'),Decimal('-1'),Decimal('0.0000001'),'1e3',' 1','1.1234567'])
def test_units_reject_floats_bools_nonfinite_precision_and_implicit_coercions(value):
    with pytest.raises(ValueError):quality.evaluate_week(CTX,POLICY,saved(value),actual())

@pytest.mark.parametrize('changes',[{'threshold_pct':0.1},{'threshold_pct':True},{'threshold_pct':Decimal('30.00001')},{'min_samples':True},{'min_samples':8},{'version':True},{'enabled':1},{'source_note':'ab'}])
def test_policy_validation_strict_precision_and_limits(changes):
    with pytest.raises(ValueError):quality.evaluate_week(CTX,replace(POLICY,**changes),saved(),actual())

@pytest.mark.parametrize('value',[True,1.5,-1,10**13])
def test_actual_units_strict(value):
    with pytest.raises(ValueError):quality.evaluate_week(CTX,POLICY,saved(),actual(value))


def test_duplicates_caps_bytes_and_invalid_labels_fail_not_partial(monkeypatch):
    with pytest.raises(ValueError,match='Duplicate'):quality.evaluate_week(CTX,POLICY,saved(predictions=(saved().predictions[0],)*2),actual())
    with pytest.raises(ValueError,match='cap'):quality.evaluate_week(CTX,POLICY,saved(predictions=(saved().predictions[0],)*1001),actual())
    with pytest.raises(ValueError):quality.evaluate_week(replace(CTX,scope=Scope('WB','bad\nlabel')),POLICY,saved(),actual())
    with pytest.raises(ValueError):quality.evaluate_week(replace(CTX,as_of=AT.replace(tzinfo=None)),POLICY,saved(),actual())
    monkeypatch.setattr(quality,'MAX_BYTES',20)
    with pytest.raises(ValueError,match='byte cap'):quality.evaluate_week(CTX,POLICY,saved(),actual())

def test_equivalent_decimal_spelling_has_canonical_evidence_hash():
    first=quality.evaluate_week(CTX,POLICY,saved(Decimal('10')),actual())
    other=quality.evaluate_week(CTX,replace(POLICY,threshold_pct=Decimal('30.0000')),saved(Decimal('10.000000')),actual())
    assert first==other
