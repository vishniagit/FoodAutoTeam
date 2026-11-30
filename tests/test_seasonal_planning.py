from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import json
import pytest
from sqlalchemy import select,event
from sqlalchemy.orm import Session
from apps.api.calendar_models import BusinessCalendar
from apps.api.models import SKU
from apps.api.workspace_models import SalesDay,ProductPolicy
from apps.api.services import seasonal_planning as service

AT=datetime(2026,12,31,22,tzinfo=timezone.utc)


def seed(engine,as_of=date(2027,1,1),full_year=True):
    start=date(as_of.year-1,1,1) if full_year else as_of-timedelta(days=56)
    with Session(engine) as db:
        day=start
        while day<as_of:
            db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account='manual',day=day,units=20 if day.month==1 else 10,stock=1,revenue=Decimal('987654.32'),ad_spend=Decimal('654.32')))
            day+=timedelta(days=1)
        db.commit()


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


def test_actual_source_bounds_and_duplicates():
    raw=[['2026-01-01','WB','x',1,1]]*50001
    assert service.bound_source(raw)==([],'source_row_limit_exceeded')
    raw=[['2026-01-01','WB','Я'*100,1,1]]*10000
    assert service.bound_source(raw)==([],'source_bytes_limit_exceeded')
    with pytest.raises(ValueError,match='Duplicate'):service.aggregate([['2026-01-01','WB','main',1,1]]*2,date(2026,3,1))
    assert service.bound_source([['2026-01-01','WB','main',True,1]])==([],'invalid_source_values')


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
