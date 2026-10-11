from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import json
import pytest
from sqlalchemy import select,event
from sqlalchemy.orm import Session
from apps.api.domains import planning as domain
from apps.api.domains.forecast_decisions import router as decisions_router
from apps.api.calendar_models import BusinessCalendar
from apps.api.models import SKU
from apps.api.workspace_models import SalesDay,ProductPolicy
from apps.api.services import seasonal_planning as service
from test_planning import planning,BODY

AT=datetime(2026,12,31,22,tzinfo=timezone.utc)


@pytest.fixture
def seasonal(planning,monkeypatch):
    client,engine,identity=planning
    client.app.include_router(decisions_router)
    monkeypatch.setattr(domain,'now',lambda:AT)
    return client,engine,identity


def seed(engine,as_of=date(2027,1,1),full_year=True):
    start=date(as_of.year-1,1,1) if full_year else as_of-timedelta(days=56)
    with Session(engine) as db:
        day=start
        while day<as_of:
            db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account='manual',day=day,units=20 if day.month==1 else 10,stock=1,revenue=Decimal('987654.32'),ad_spend=Decimal('654.32')))
            day+=timedelta(days=1)
        db.commit()


def preview(client,**extra):
    response=client.post('/planning/preview',json={**BODY,'forecast_mode':'seasonal',**extra})
    assert response.status_code==200,response.text
    return response.json()


def test_local_business_date_year_boundary_current_day_and_financial_projection(seasonal):
    client,engine,_=seasonal;seed(engine)
    with Session(engine) as db:
        db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account='current',day=date(2027,1,1),units=9999999,stock=1,revenue=999999))
        db.add(SalesDay(tenant_id='two',sku_id='two',channel='WB',account='foreign',day=date(2026,12,31),units=9999999,stock=1,revenue=999999));db.commit()
    statements=[]
    def capture(_,__,statement,___,____,_____):
        if 'sales_days' in statement:statements.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:result=preview(client)
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert result['as_of']=='2027-01-01' and result['seasonal_source']['business_timezone']=='Europe/Moscow'
    assert result['forecast']['seasonal_report']['profile']['source_years']==[2026]
    assert result['forecast']['weeks'][0]=='140.000000'
    assert result['seasonal_source']['registered_labels_count']==1
    assert result['seasonal_source']['raw_rows_scanned']==365
    assert all('revenue' not in statement and 'ad_spend' not in statement for statement in statements)
    assert '987654' not in json.dumps(result) and '654.32' not in json.dumps(result)
    assert result['recommendation']['quantity']==275 # 14 Jan days*20 minus5 physical/available stock
    assert result['forecast']['procurement_basis']['demand_units']=='280.000000'


def test_business_timezone_override_and_sku_version_cas(seasonal):
    client,engine,_=seasonal;seed(engine)
    with Session(engine) as db:
        db.add(BusinessCalendar(tenant_id='one',timezone='UTC'));db.commit()
    result=preview(client,sku_version=1)
    assert result['as_of']=='2026-12-31' and result['history'][-1]['day']=='2026-12-30'
    assert client.post('/planning/preview',json={**BODY,'forecast_mode':'seasonal','sku_version':True}).status_code==422
    with Session(engine) as db:db.get(SKU,'one').version+=1;db.commit()
    assert client.post('/planning/preview',json={**BODY,'forecast_mode':'seasonal','sku_version':1}).status_code==409
    assert client.post('/forecast-decisions',json={**BODY,'title':'Stale selected SKU','forecast_mode':'seasonal','sku_version':1}).status_code==409


def test_seasonal_saved_replay_frozen_after_live_changes_and_baseline_version_preserved(seasonal):
    client,engine,_=seasonal;seed(engine)
    response=client.post('/forecast-decisions',json={**BODY,'title':'Seasonal frozen forecast','forecast_mode':'seasonal','sku_version':1})
    assert response.status_code==201,response.text
    row=response.json();assert row['algorithm_version']=='seasonal-calendar56-v1'
    snapshot=row['result_snapshot']
    assert client.get(f"/forecast-decisions/{row['id']}/replay").json()['matches']
    with Session(engine) as db:
        db.get(SKU,'one').stock=555
        db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='one')).safety_days=99
        for sale in db.scalars(select(SalesDay).where(SalesDay.tenant_id=='one')):sale.units=999
        db.commit()
    replay=client.get(f"/forecast-decisions/{row['id']}/replay").json()
    assert replay['matches'] and replay['recommendation']==snapshot['recommendation']
    baseline=client.post('/forecast-decisions',json={**BODY,'title':'Legacy baseline unchanged'}).json()
    assert baseline['algorithm_version']=='weighted56-v1'
    assert 'forecast_mode' not in baseline['input_snapshot']['scenario'] and 'sku_version' not in baseline['input_snapshot']['scenario']
    assert client.get(f"/forecast-decisions/{baseline['id']}/replay").json()['matches']


def test_registered_account_labels_missing_dates_censored_without_future_leak():
    as_of=date(2026,3,1)
    raw=[[(as_of-timedelta(days=i)).isoformat(),'WB','old',10,1] for i in range(1,57)]
    before=service.rolling(raw,as_of)
    raw.append([(as_of-timedelta(days=1)).isoformat(),'WB','new',100,1])
    observations,coverage=service.aggregate(raw,as_of)
    assert coverage['excluded_incomplete_account_dates']==55
    assert sum(row.stock>0 for row in observations)==1
    after=service.rolling(raw,as_of)
    assert after['rows']==before['rows'][:-1]
    assert after['sample_count']==13 and after['excluded_account_or_stockout_targets']==1
    assert all(row['registered_labels_count']==1 for row in after['rows'])


def test_exact_summed_demand_and_fractional_shelf_not_repeating_mean_rounding():
    report={'daily_forecast':[{'units':'1.000000'}]*84}
    params={'lead_days':7,'safety_days':0,'shelf_life_days':5,'moq':1,'pack_size':1}
    basis=service.demand_basis(report,params)
    assert basis['demand_units']=='7.000000' and Decimal(basis['shelf_demand_units'])==Decimal('2.5')
    raw=[[(date(2026,3,1)-timedelta(days=i)).isoformat(),'WB','main',1,1] for i in range(1,57)]
    params['shelf_life_days']=180
    result=service.compute(raw,{},date(2026,3,1),{'manual_daily':None,'correction_reason':''},params,0,0,0,True,False)
    assert result['recommendation']['quantity']==7
    assert result['forecast']['procurement_basis']['shelf_horizon_capped']
    params.update(lead_days=85)
    assert service.compute(raw,{},date(2026,3,1),{'manual_daily':None,'correction_reason':''},params,0,0,0,True,False)['recommendation']['reason_code']=='unsupported_forecast_horizon'


def test_manual_daily_is_flat_conditional_and_profile_decimal_validated(seasonal):
    client,engine,_=seasonal;seed(engine)
    result=preview(client,lead_days=100,manual_daily='1.125',correction_reason='Manual future plan')
    assert result['forecast']['weeks']==['7.875000']*12
    assert result['forecast']['procurement_basis']['basis']=='manual_flat_daily'
    assert result['forecast']['procurement_basis']['horizon_supported']
    assert result['forecast']['seasonal_report']['weeks'][0]=='140.000000'
    for extra in ({'season':'1.2'},{'manual_monthly_profile':{'factors':['1']*11,'source':'Manual season','version':1,'effective_from':'2026-01-01','effective_until':'2027-12-31'}}):
        assert client.post('/planning/preview',json={**BODY,'forecast_mode':'seasonal',**extra}).status_code==422


def test_source_caps_have_explicit_no_partial_math_and_replay(seasonal,monkeypatch):
    client,engine,_=seasonal;seed(engine,full_year=False)
    monkeypatch.setattr(service,'MAX_RAW_BYTES',10)
    result=preview(client)
    assert result['recommendation']['reason_code']=='source_bytes_limit_exceeded'
    assert result['seasonal_source']['raw']==[] and result['history']==[]
    assert result['forecast']['observed_days']==0
    row=client.post('/forecast-decisions',json={**BODY,'title':'Bounded source blocker','forecast_mode':'seasonal'}).json()
    assert client.get(f"/forecast-decisions/{row['id']}/replay").json()['matches']
    assert client.post(f"/forecast-decisions/{row['id']}/decision",json={'version':1,'action':'approve'}).status_code==422


def test_actual_source_bounds_and_duplicates():
    raw=[['2026-01-01','WB','x',1,1]]*50001
    assert service.bound_source(raw)==([],'source_row_limit_exceeded')
    raw=[['2026-01-01','WB','Я'*100,1,1]]*10000
    assert service.bound_source(raw)==([],'source_bytes_limit_exceeded')
    with pytest.raises(ValueError,match='Duplicate'):service.aggregate([['2026-01-01','WB','main',1,1]]*2,date(2026,3,1))
    assert service.bound_source([['2026-01-01','WB','main',True,1]])==([],'invalid_source_values')


def test_manual_monthly_profile_and_zero_actual_backtest_saved_replay(seasonal):
    client,engine,_=seasonal;seed(engine,full_year=False)
    profile={'factors':['1.125']*12,'source':'Explicit declared monthly assumptions','version':7,'effective_from':'2026-01-01','effective_until':'2027-12-31'}
    result=preview(client,manual_monthly_profile=profile)
    report=result['forecast']['seasonal_report']
    assert report['profile']['state']=='manual' and report['profile']['manual_version']==7
    assert report['weeks']==['70.000000']*12
    row=client.post('/forecast-decisions',json={**BODY,'title':'Manual monthly assumptions','forecast_mode':'seasonal','manual_monthly_profile':profile}).json()
    assert client.get(f"/forecast-decisions/{row['id']}/replay").json()['matches']
    bad={**profile,'factors':[1.125]*12}
    assert client.post('/planning/preview',json={**BODY,'forecast_mode':'seasonal','manual_monthly_profile':bad}).status_code==422
    assert client.post('/planning/preview',json={**BODY,'manual_monthly_profile':profile}).status_code==422
    with Session(engine) as db:
        for sale in db.scalars(select(SalesDay).where(SalesDay.tenant_id=='one')):sale.units=0
        db.commit()
    result=preview(client)
    assert result['backtest']['mape_pct'] is None and result['backtest']['mape_missing_reason']=='zero_actual_demand'
    assert result['backtest']['sample_count']==14


def test_partial_account_coverage_is_censored_without_fabricated_observed_stockout():
    as_of=date(2026,3,1)
    raw=[[(as_of-timedelta(days=i)).isoformat(),'WB','old',10,1] for i in range(1,57)]
    raw.append([(as_of-timedelta(days=1)).isoformat(),'Ozon','new',10,1])
    params={'lead_days':7,'safety_days':7,'shelf_life_days':180,'moq':1,'pack_size':1}
    result=service.compute(raw,{},as_of,{'manual_daily':None,'correction_reason':''},params,0,0,0,True,False)
    assert result['excluded_stockout_days']==0 and result['excluded_censored_days']==55
    training=result['forecast']['seasonal_report']['training']
    assert training['recorded_stockout_dates']==0 and training['censored_training_dates']==55
    assert training['incomplete_account_training_dates']==55 and training['censor_overlap_dates']==0
    assert result['seasonal_source']['recorded_oos_dates']==0
    assert result['seasonal_source']['incomplete_account_dates']==55
    assert result['seasonal_source']['censor_overlap_dates']==0
    raw.append([(as_of-timedelta(days=2)).isoformat(),'Ozon','new',10,0])
    result=service.compute(raw,{},as_of,{'manual_daily':None,'correction_reason':''},params,0,0,0,True,False)
    assert result['excluded_stockout_days']==1 and result['excluded_censored_days']==55
    assert result['seasonal_source']['incomplete_account_dates']==54
    assert result['seasonal_source']['censor_overlap_dates']==0
