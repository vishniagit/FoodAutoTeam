from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import pytest
from sqlalchemy import delete, event, select
from sqlalchemy.orm import Session
from apps.api.domains import planning as domain
from apps.api.domains.forecast_decisions import router as decisions_router
from apps.api.models import SKU
from apps.api.workspace_models import SalesDay, ProductPolicy, PurchaseOrder, Receipt
from apps.api.services import scoped_planning as service
from test_planning import planning, BODY  # noqa: F401

AT=datetime(2026,12,31,22,tzinfo=timezone.utc)
SCOPE={'channel':'WB','manual_account_label':'main'}


@pytest.fixture
def scoped(planning,monkeypatch):
    client,engine,user=planning;client.app.include_router(decisions_router)
    monkeypatch.setattr(domain,'now',lambda:AT)
    with Session(engine) as db:
        for i in range(1,57):
            for channel,account,units in [('WB','main',3),('WB','other',7),('Ozon','main',100)]:
                db.add(SalesDay(tenant_id='one',sku_id='one',channel=channel,account=account,day=date(2027,1,1)-timedelta(days=i),units=units,stock=10,revenue=987654,ad_spend=654321))
        for tenant,day,channel,account in [('one',date(2027,1,1),'WB','future'),('one',date(2027,1,2),'WB','future'),('two',date(2026,12,31),'WB','private')]:
            db.add(SalesDay(tenant_id=tenant,sku_id=tenant,channel=channel,account=account,day=day,units=999,stock=10,revenue=987654))
        db.commit()
    return client,engine,user


def preview(client,**extra):
    response=client.post('/planning/preview',json={**BODY,'demand_scope':SCOPE,**extra})
    assert response.status_code==200,response.text
    return response.json()


def test_exact_scope_business_date_scalar_sql_private_exclusion_and_global_stock(scoped):
    client,engine,_=scoped;queries=[]
    def capture(_,__,statement,*___):queries.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:result=preview(client)
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert result['as_of']=='2027-01-01' and result['scoped_source']['timezone']=='Europe/Moscow'
    assert result['algorithm_version']=='weighted56-scoped-v2' and result['forecast']['daily']=='3.000000'
    assert result['recommendation']['quantity']==40 and not result['recommendation']['blocked']
    assert result['inventory_scope']=='tenant_sku_global_not_allocated_to_demand_scope'
    assert result['stock']==result['available_stock']==5 and result['forecast']['procurement_basis']['demand_units']=='42.000000'
    assert result['scoped_report']['coverage']['registered_labels_count']==1
    assert '987654' not in json.dumps(result) and '654321' not in json.dumps(result) and 'private' not in json.dumps(result)
    assert all('revenue' not in sql and 'ad_spend' not in sql and 'unit_cost' not in sql and 'skus.cost' not in sql and 'min_margin_pct' not in sql for sql in queries)
    assert all('LIMIT' in sql for sql in queries if 'sales_days' in sql)
    assert preview(client,demand_scope={'channel':'WB','manual_account_label':None})['forecast']['daily']=='10.000000'
    assert preview(client,demand_scope={'channel':'Ozon','manual_account_label':'main'})['forecast']['daily']=='100.000000'


def test_omitted_or_null_scope_preserves_legacy_shape_and_replays(scoped):
    client,_,_=scoped
    omitted=client.post('/forecast-decisions',json={**BODY,'title':'Legacy unchanged'}).json()
    null=client.post('/forecast-decisions',json={**BODY,'title':'Legacy unchanged','demand_scope':None}).json()
    assert omitted['algorithm_version']==null['algorithm_version']=='weighted56-v1'
    assert omitted['input_snapshot']==null['input_snapshot'] and omitted['result_snapshot']==null['result_snapshot']
    assert 'demand_scope' not in omitted['input_snapshot']['scenario'] and 'scoped_source' not in omitted['result_snapshot']
    assert client.get('/forecast-decisions/'+omitted['id']+'/replay').json()['matches']
    seasonal=client.post('/forecast-decisions',json={**BODY,'title':'Legacy seasonal unchanged','forecast_mode':'seasonal'}).json()
    assert seasonal['algorithm_version']=='seasonal-calendar56-v1'
    assert client.get('/forecast-decisions/'+seasonal['id']+'/replay').json()['matches']


@pytest.mark.parametrize('mode',['baseline','seasonal'])
def test_frozen_scoped_replay_after_sources_changed_and_current_cost_redaction(scoped,mode):
    client,engine,user=scoped
    response=client.post('/forecast-decisions',json={**BODY,'title':'Scoped immutable evidence','forecast_mode':mode,'demand_scope':SCOPE})
    assert response.status_code==201,response.text
    row=response.json();before=deepcopy(row['result_snapshot'])
    assert row['input_snapshot']['scenario']['demand_scope']==SCOPE and row['version']==1
    assert row['result_snapshot']['confidence']['missing_dates_in_observed_span']==0
    assert client.get('/forecast-decisions/'+row['id']+'/replay').json()['matches']
    with Session(engine) as db:
        sku=db.get(SKU,'one');sku.stock=1000;sku.cost=Decimal('123456.78');sku.version+=1
        for day in db.scalars(select(SalesDay).where(SalesDay.tenant_id=='one')):day.units=88
        policy=db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id=='one'));policy.safety_days=20;db.commit()
    assert client.get('/forecast-decisions/'+row['id']+'/replay').json()['matches']
    user['roles']=['logistician']
    saved=next(item for item in client.get('/forecast-decisions').json() if item['id']==row['id'])
    assert saved['result_snapshot']==before and 'cost' not in saved['input_snapshot']['sku']
    assert '123456.78' not in json.dumps(saved)


def test_empty_manual_or_caps_failclosed_and_decision_cannot_bypass(scoped,monkeypatch):
    client,_,_=scoped
    result=preview(client,demand_scope={'channel':'WB','manual_account_label':'absent'},manual_daily='999',correction_reason='Launch estimate')
    assert result['forecast']['daily'] is None and result['forecast']['weeks']==[]
    assert result['recommendation']['blocked'] and not result['forecast']['manual_daily_applied']
    monkeypatch.setattr(service.model,'MAX_ROWS',10)
    row=client.post('/forecast-decisions',json={**BODY,'title':'Capped source','demand_scope':SCOPE,'manual_daily':'999','correction_reason':'Launch estimate'}).json()
    assert row['result_snapshot']['scoped_source']['blocker']=='source_row_limit_exceeded'
    assert row['result_snapshot']['history']==[] and row['result_snapshot']['forecast']['daily'] is None
    assert client.post('/forecast-decisions/'+row['id']+'/decision',json={'version':1,'action':'approve','quantity':100,'reason':'Manual override'}).status_code==422
    assert client.get('/forecast-decisions/'+row['id']+'/replay').json()['matches']


def test_inventory_caps_no_partial_source_and_local_expired_lot(scoped,monkeypatch):
    client,engine,_=scoped
    with Session(engine) as db:
        db.add(PurchaseOrder(id='o',tenant_id='one',sku_id='one',supplier_id='supplier-one',quantity=5,unit_cost=987654,expected_on=date(2027,1,2),status='approved'))
        db.add(Receipt(tenant_id='one',order_id='o',received=5,defective=0,remaining=5,lot='lot',note='private',expires_on=date(2027,1,1)))
        db.commit()
    result=preview(client)
    assert result['available_stock']==0 and result['stock_balance']['expired']==5
    monkeypatch.setattr(service,'MAX_INVENTORY_ROWS',0)
    result=preview(client,in_transit=0)
    assert result['recommendation']['reason_code']=='inventory_source_limit_exceeded'
    assert result['scoped_report']['inventory']['available'] is None and not result['scoped_report']['inventory']['consistent']
    assert result['available_stock'] is result['in_transit'] is result['actual_in_transit'] is None
    row=client.post('/forecast-decisions',json={**BODY,'title':'Unknown inventory','demand_scope':SCOPE}).json()
    assert client.get('/forecast-decisions/'+row['id']+'/replay').json()['matches']


def test_seasonal_horizon_manual_fractional_flat_and_shelf_cap(scoped):
    client,_,_=scoped
    result=preview(client,forecast_mode='seasonal',manual_daily='1.125',correction_reason='Fractional forecast')
    assert result['forecast']['daily']=='1.125000' and result['forecast']['weeks'][0]=='7.875000'
    assert result['forecast']['procurement_basis']['demand_units']=='15.750000'
    result=preview(client,forecast_mode='seasonal',lead_days=100)
    assert result['recommendation']['reason_code']=='unsupported_forecast_horizon'
    assert result['forecast']['procurement_basis']['shelf_horizon_capped']


def test_scoped_seasonal_year_profile_first_horizon_demand_and_saved_replay(scoped):
    client,engine,_=scoped
    with Session(engine) as db:
        db.execute(delete(SalesDay).where(SalesDay.tenant_id=='one',SalesDay.channel=='WB',SalesDay.account=='main'))
        day=date(2026,1,1)
        while day<date(2027,1,1):
            db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account='main',day=day,units=20 if day.month==1 else 10,stock=1,revenue=987654))
            day+=timedelta(days=1)
        db.commit()
    result=preview(client,forecast_mode='seasonal')
    assert result['forecast']['seasonal_report']['profile']['source_years']==[2026]
    assert result['forecast']['procurement_basis']['demand_units']=='280.000000'
    assert result['forecast']['procurement_basis']['average_daily']=='20.000000'
    assert result['recommendation']['quantity']==275
    assert Decimal(result['forecast']['daily'])!=Decimal(20)  #84-day mean differs from lead+safety basis.
    row=client.post('/forecast-decisions',json={**BODY,'title':'Seasonal scoped horizon','forecast_mode':'seasonal','demand_scope':SCOPE}).json()
    assert client.get('/forecast-decisions/'+row['id']+'/replay').json()['matches']


def test_registered_label_options_paging_cursors_scope_and_no_finance(scoped):
    client,engine,user=scoped
    with Session(engine) as db:
        for index in range(28):db.add(SalesDay(tenant_id='one',sku_id='one',channel='WB',account=f'a{index:03}',day=date(2026,12,31),units=1,stock=1,revenue=987654))
        db.commit()
    first=client.get('/planning/demand-options?sku_id=one&channel=WB').json()
    assert len(first['items'])==25 and first['has_more'] and first['as_of']=='2027-01-01'
    assert first['basis']=='manual_recorded_labels_not_authenticated_cabinets' and not first['external_coverage_verified']
    second=client.get('/planning/demand-options',params={'sku_id':'one','channel':'WB','cursor':first['next_cursor']}).json()
    labels=[row['manual_account_label'] for row in first['items']+second['items']]
    assert len(set(labels))==30 and 'future' not in labels and 'private' not in labels and second['next_cursor'] is None
    assert client.get('/planning/demand-options',params={'sku_id':'one','channel':'Ozon','cursor':first['next_cursor']}).status_code==422
    user['id']='other'
    assert client.get('/planning/demand-options',params={'sku_id':'one','channel':'WB','cursor':first['next_cursor']}).status_code==422
    assert client.get('/planning/demand-options?sku_id=two').status_code==404


@pytest.mark.parametrize('scope',[{'channel':None,'manual_account_label':'main'},{'channel':'WB','manual_account_label':' main'},
    {'channel':'manual','manual_account_label':None},{'channel':'WB','manual_account_label':'main','external_verified':True}])
def test_invalid_scope_and_tenant_roles_cas(scoped,scope):
    client,_,user=scoped
    assert client.post('/planning/preview',json={**BODY,'demand_scope':scope}).status_code==422
    assert client.post('/planning/preview',json={**BODY,'demand_scope':SCOPE,'sku_version':9}).status_code==409
    assert client.post('/planning/preview',json={**BODY,'sku_id':'two','demand_scope':SCOPE}).status_code==404
    user['roles']=['viewer']
    assert client.post('/planning/preview',json={**BODY,'demand_scope':SCOPE}).status_code==403
    assert client.get('/planning/demand-options?sku_id=one').status_code==403
