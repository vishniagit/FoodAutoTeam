from datetime import date,timedelta,timezone
from decimal import Decimal
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Audit,now
from apps.api.analytics_models import AnalyticsSnapshot,DataSourceFreshness
from apps.api.workspace_models import FinanceLine,ImportBatch,Receipt,SalesDay
from test_api import client,login
from test_workspace import sku,ledger
from test_lot_costs import create_lot


def period(kind='pnl',**extra):
    return {'kind':kind,'start':now().date().isoformat(),'end':now().date().isoformat(),**extra}


def finance(client):
    data=ledger(client,[{'article':'revenue','amount':'100.00','quantity':2},{'article':'cost','amount':'-30.00','quantity':2},{'article':'storage','amount':'-0.01','sku_code':None}])
    response=client.post('/ledger/import',json=data);assert response.status_code==200,response.text
    return data


def test_snapshot_pnl_matches_shared_report_exact_money_and_idempotence(client):
    login(client);finance(client)
    baseline=client.get('/ledger/pnl').json()
    result=client.post('/data-marts',json=period());assert result.status_code==201,result.text
    row=result.json();assert row['inputs_current'] and not row['financial_posting']
    for key in ('rows','totals','complete','unmatched'):assert row['result'][key]==baseline[key]
    repeated=client.post('/data-marts',json=period());assert repeated.status_code==200 and repeated.json()['id']==row['id'] and repeated.json()['unchanged']
    detail=client.get('/data-marts/'+row['id']).json()
    assert detail['inputs']['finance_reports'][0]['revision']==1
    assert detail['sources'][0]['max_updated_at'] and detail['sources'][0]['declared_as_of'] is None
    assert client.get('/data-marts/'+row['id']+'/validation').json()=={'input_hash_valid':True,'calculation_valid':True,'calculation_version':1}
    with Session(app.state.engine) as db:
        assert len(db.scalars(select(AnalyticsSnapshot)).all())==1
        assert len(db.scalars(select(Audit).where(Audit.action=='analytics.snapshot_generated')).all())==1
        assert len(db.scalars(select(FinanceLine)).all())==3


def test_corrections_make_new_snapshot_preserve_old_and_detect_changes_without_version(client):
    login(client);data=finance(client);old=client.post('/data-marts',json=period()).json()
    data['rows'][0]['amount']='200.00';data['control_total']='169.99'
    assert client.post('/ledger/import',json=data).status_code==200
    detail=client.get('/data-marts/'+old['id']).json();assert not detail['inputs_current'] and detail['result']['totals']['revenue']=='100.00'
    new=client.post('/data-marts',json=period()).json();assert new['id']!=old['id'] and new['result']['totals']['revenue']=='200.00'
    with Session(app.state.engine) as db:
        db.scalar(select(FinanceLine).where(FinanceLine.article=='revenue')).amount=Decimal('201');db.commit()
    assert not client.get('/data-marts/'+new['id']).json()['inputs_current']


@pytest.mark.parametrize('kind',['pnl','sales','procurement'])
def test_missing_source_is_unavailable_not_a_measured_zero(client,kind):
    login(client)
    result=client.post('/data-marts',json=period(kind,start='1999-01-01',end='1999-01-01'))
    assert result.status_code==201,result.text
    row=result.json();assert row['result']['availability']=='no_data' and not row['result']['complete']
    assert all(value is None for value in row['result']['totals'].values())
    assert any(source['freshness_status']=='missing' for source in row['sources'])


def test_manual_freshness_is_separate_explicit_bounded_cas_and_clock_independent(client,monkeypatch):
    login(client);finance(client)
    body={'version':0,'expected_interval_hours':24,'declared_as_of':(now()-timedelta(hours=1)).isoformat(),'source_note':'Закрытый отчёт проверен вручную'}
    saved=client.put('/data-marts/sources/finance_reports',json=body);assert saved.status_code==200,saved.text
    assert saved.json()['freshness_status']=='fresh'
    assert client.put('/data-marts/sources/finance_reports',json=body).status_code==409
    snapshot=client.post('/data-marts',json=period()).json()
    instant=now()+timedelta(hours=48);monkeypatch.setattr('apps.api.domains.data_marts.now',lambda:instant)
    updated=client.get('/data-marts/'+snapshot['id']).json()
    assert updated['inputs_current'] and updated['sources'][0]['freshness_status']=='fresh'
    assert updated['current_sources'][0]['freshness_status']=='stale'
    same=client.post('/data-marts',json={'kind':'pnl','start':snapshot['start'],'end':snapshot['end']})
    assert same.status_code==200 and same.json()['id']==snapshot['id']
    missing=client.put('/data-marts/sources/lot_costs',json={**body,'source_note':'Документ ожидается'})
    assert missing.status_code==200 and missing.json()['freshness_status']=='missing' and missing.json()['row_count']==0


@pytest.mark.parametrize('override',[{'declared_as_of':'2026-01-01T12:00:00'},{'declared_as_of':'2100-01-01T12:00:00Z'},{'expected_interval_hours':0},{'source_note':'  '}])
def test_invalid_manual_marks_rejected(client,override):
    login(client)
    body={'version':0,'expected_interval_hours':24,'declared_as_of':None,'source_note':'Источник проверен',**override}
    assert client.put('/data-marts/sources/finance_reports',json=body).status_code==422
    with Session(app.state.engine) as db:assert not db.scalars(select(DataSourceFreshness)).all()


def test_domain_permissions_financial_separation_and_tenant(client):
    login(client);finance(client);snapshot=client.post('/data-marts',json=period()).json()
    with Session(app.state.engine) as db:
        foreign=AnalyticsSnapshot(tenant_id='foreign',kind='pnl',start=now().date(),end=now().date(),calculation_version=1,input_hash='foreign',inputs={},sources=[],result={},creator='foreign')
        db.add(foreign);db.commit();identity=foreign.id
    assert client.get('/data-marts/'+identity).status_code==404
    login(client,'designer')
    assert 'pnl' not in [t['kind'] for t in client.get('/data-marts/types').json()]
    assert not client.get('/data-marts').json()
    assert client.get('/data-marts/'+snapshot['id']).status_code==403
    assert client.get('/data-marts?kind=pnl').status_code==403
    assert 'finance_reports' not in [r['key'] for r in client.get('/data-marts/sources').json()]
    assert client.put('/data-marts/sources/finance_reports',json={'version':0,'source_note':'Документ'}).status_code==403
    login(client,'analyst');assert client.get('/data-marts/'+snapshot['id']).status_code==200 and client.post('/data-marts',json=period()).status_code==403
    login(client,'finance');assert client.post('/data-marts',json=period()).status_code==200


def test_procurement_snapshot_excludes_costs_and_tenant_lots(client):
    login(client);receipt,order,_=create_lot(defective=1,quarantined=True)
    create_lot('foreign',received=10)
    generated=client.post('/data-marts',json=period('procurement'));assert generated.status_code==201,generated.text
    row=generated.json();assert row['result']['totals']['received_units']==3 and row['result']['totals']['defective_units']==1
    assert row['result']['rows'][0]['quarantined_remaining']==2
    login(client,'buyer');detail=client.get('/data-marts/'+row['id']).json()
    assert all('unit_cost' not in order for order in detail['inputs']['purchase_orders'])
    assert 'total_cost' not in str(detail) and len(detail['inputs']['receipts'])==1
    assert client.post('/data-marts',json=period('procurement')).status_code==200
    with Session(app.state.engine) as db:
        db.get(Receipt,receipt).remaining=1;db.commit()
    assert not client.get('/data-marts/'+row['id']).json()['inputs_current']


def test_sales_has_observation_metrics_zero_revenue_drr_unknown(client):
    login(client);product=sku(client)
    assert client.post('/sales/days',json={'sku_id':product['id'],'channel':'WB','day':now().date().isoformat(),'units':0,'stock':0,'revenue':'0.00','ad_spend':'10.00'}).status_code==200
    row=client.post('/data-marts',json=period('sales')).json()
    assert row['result']['availability']=='observed_rows_only' and row['result']['totals']['revenue']=='0.00'
    assert row['result']['rows'][0]['drr_pct'] is None and row['result']['rows'][0]['out_of_stock']
    assert row['result']['limitations']
    assert client.get('/data-marts/'+row['id']+'/validation').json()['calculation_valid']


def test_corrupt_foreign_finance_references_are_unmatched_not_disclosed(client):
    login(client);finance(client)
    with Session(app.state.engine) as db:
        line=db.scalar(select(FinanceLine).where(FinanceLine.article=='cost'));line.sku_id='foreign-sku';line.batch_id='foreign-report';db.commit()
    result=client.post('/data-marts',json=period()).json()['result']
    assert not result['complete'] and any('SKU' in r['reason'] for r in result['unmatched'])
    assert any('отчёт' in r['reason'] for r in result['unmatched'])


@pytest.mark.parametrize('extra',[{'start':'2026-12-01','end':'2026-01-01'},{'start':'2020-01-01','end':'2026-01-01'}])
def test_bad_period_and_unknown_kind(client,extra):
    login(client);assert client.post('/data-marts',json=period(**extra)).status_code==422
    assert client.post('/data-marts',json=period('unknown')).status_code==404


def test_snapshot_generation_rolls_back_with_audit_failure(client,monkeypatch):
    login(client);finance(client)
    def fail(*args,**kwargs):raise RuntimeError('audit unavailable')
    monkeypatch.setattr('apps.api.domains.data_marts.log',fail)
    with pytest.raises(RuntimeError):client.post('/data-marts',json=period())
    with Session(app.state.engine) as db:
        assert not db.scalars(select(AnalyticsSnapshot)).all()
        assert len(db.scalars(select(FinanceLine)).all())==3


def test_validation_uses_frozen_inputs_and_detects_snapshot_corruption(client):
    login(client);finance(client);row=client.post('/data-marts',json=period()).json()
    with Session(app.state.engine) as db:
        db.scalar(select(FinanceLine).where(FinanceLine.article=='revenue')).amount=Decimal('400');db.commit()
    assert client.get('/data-marts/'+row['id']+'/validation').json()['calculation_valid']
    with Session(app.state.engine) as db:
        snapshot=db.get(AnalyticsSnapshot,row['id']);snapshot.result={**snapshot.result,'complete':False};db.commit()
    validation=client.get('/data-marts/'+row['id']+'/validation').json()
    assert validation['input_hash_valid'] and not validation['calculation_valid']


def test_change_during_generation_returns_conflict_without_snapshot(client,monkeypatch):
    login(client);finance(client)
    from apps.api.domains import data_marts
    original=data_marts.collect;calls=0
    def changing(*args,**kwargs):
        nonlocal calls
        result=original(*args,**kwargs);calls+=1
        return (*result[:3],('changed' if calls==2 else result[3]))
    monkeypatch.setattr(data_marts,'collect',changing)
    assert client.post('/data-marts',json=period()).status_code==409
    with Session(app.state.engine) as db:assert not db.scalars(select(AnalyticsSnapshot)).all()
