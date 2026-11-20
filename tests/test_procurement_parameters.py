"""Synthetic procurement facts only; no imported operational or bank rows."""
from datetime import timedelta,datetime,timezone
from decimal import Decimal
from uuid import uuid4
import pytest
from sqlalchemy import select,func,text
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import facts
from apps.api.main import app
from apps.api.models import SKU,now
from apps.api.workspace_models import Supplier
from apps.api.supplier_sku_models import SKUProcurementParameter as Parameter,SKUProcurementParameterHistory as History
from apps.api.calculation_models import CalculationImport as Batch,CalculationSourceRow as Row
from apps.api.marketplace_work_models import MarketplaceOffer as Offer,MarketplaceJob as Job,MarketplacePage as Page
from apps.api.services.marketplace_reports import today


def supplier(tenant='demo'):
    with Session(app.state.engine) as db:
        s=Supplier(tenant_id=tenant,name='Synthetic supplier',country='RU',language='Русский',status='active',lead_days=999,moq=999,pack_size=999,version=1)
        db.add(s);db.commit();return s.id


def body(sku,supplier_id,**values):
    return {'sku_id':sku,'version':0,'supplier_id':supplier_id,'unit_price':'12.345678','production_days':10,'delivery_days':4,
            'moq':20,'pack_units':10,'shelf_life_days':180,'safety_days':7,'source_ref':'Synthetic specification','effective_on':str(today()),**values}


def test_explicit_parameters_drive_recommendation_without_supplier_defaults_or_cost_edits(client):
    sku,_,_=facts(client);sid=supplier();login(client)
    initial=next(r for r in client.get('/v2/supply/parameters').json()['items'] if r['sku_id']==sku)
    assert initial['version']==0 and initial['production_days'] is None and initial['moq'] is None
    missing=next(r for r in client.get('/v2/supply/recommendations').json()['items'] if r['id']==sku)
    assert missing['quantity'] is None and missing['estimate_quantity'] is None
    with Session(app.state.engine) as db:cost=db.get(SKU,sku).cost
    result=client.post('/v2/supply/parameters/batch',json={'items':[body(sku,sid)]})
    assert result.status_code==200,result.text
    row=next(r for r in client.get('/v2/supply/recommendations').json()['items'] if r['id']==sku)
    assert row['parameters_complete'] and row['lead_days']==14 and row['moq']==20 and row['pack_size']==10
    assert row['quantity']==50 and row['supplier_id']==sid
    order={'idempotency_key':str(uuid4()),'items':[{'sku_id':sku,'sku_version':row['version'],'supplier_id':sid,'supplier_version':1,
        'parameter_version':row['parameter_version'],'quantity':50,'unit_cost':'12.35','expected_on':str(today()+timedelta(days=14))}]}
    preview=client.post('/v2/supply/orders/preview',json=order);assert preview.status_code==200,preview.text
    with Session(app.state.engine) as db:
        assert db.get(SKU,sku).cost==cost and db.get(Supplier,sid).moq==999
        assert db.scalar(select(History)).snapshot['unit_price']=='12.345678'
    # Incomplete parameters stay incomplete: a deliberate zero lead is supported.
    saved=client.post('/v2/supply/parameters/batch',json={'items':[body(sku,sid,version=1,production_days=0,delivery_days=0,moq=None)]})
    assert saved.status_code==200,saved.text
    row=next(r for r in client.get('/v2/supply/recommendations').json()['items'] if r['id']==sku)
    assert row['quantity'] is None and row['lead_days']==0 and row['moq'] is None and 'moq' in row['missing_parameters']
    assert client.post('/v2/supply/orders/preview',json=order).status_code==409


def test_batch_cas_rolls_back_earlier_items_and_isolates_tenants(client):
    sku,_,_=facts(client);sid=supplier();foreign=supplier('foreign');login(client)
    first=client.post('/v2/supply/parameters/batch',json={'items':[body(sku,sid)]});assert first.status_code==200
    with Session(app.state.engine) as db:
        other=SKU(tenant_id='demo',code='SYNTH-OTHER',name='Other synthetic',category='',stock=0,cost=0,price=0,version=1);db.add(other);db.commit();other_id=other.id
    bad=client.post('/v2/supply/parameters/batch',json={'items':[body(other_id,sid),body(sku,sid,version=0)]})
    assert bad.status_code==409
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(Parameter))==1 and db.scalar(select(func.count()).select_from(History))==1
    assert client.post('/v2/supply/parameters/batch',json={'items':[body(sku,foreign,version=1)]}).status_code==404
    assert client.post('/v2/supply/parameters/batch',json={'items':[body('unknown',sid)]}).status_code==404
    login(client,'viewer');assert client.post('/v2/supply/parameters/batch',json={'items':[body(sku,sid)]}).status_code==403


@pytest.mark.parametrize('change',[{'production_days':True},{'moq':0},{'unit_price':'NaN'},{'delivery_days':-1},{'effective_on':'tomorrow'}])
def test_invalid_parameters_never_write_history(client,change):
    # Tomorrow is taken when the test runs, not at collection: a long run can cross midnight (MSK).
    if change.get('effective_on')=='tomorrow':change={'effective_on':str(today()+timedelta(days=1))}
    sku,_,_=facts(client);sid=supplier();login(client)
    assert client.post('/v2/supply/parameters/batch',json={'items':[body(sku,sid,**change)]}).status_code==422
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(History))==0


def test_history_is_append_only_in_database(client):
    sku,_,_=facts(client);sid=supplier();login(client)
    assert client.post('/v2/supply/parameters/batch',json={'items':[body(sku,sid)]}).status_code==200
    with app.state.engine.begin() as conn:
        with pytest.raises(Exception,match='append-only'):conn.execute(text("DELETE FROM sku_procurement_parameter_history"))


def evidence(sku,day):
    with Session(app.state.engine) as db:
        batch=Batch(tenant_id='demo',name='Synthetic commercial snapshot',source_ref='Synthetic source',fingerprint='f'*64,metadata_snapshot={'captured_on':str(day)},created_by='synthetic');db.add(batch);db.flush()
        db.add(Row(tenant_id='demo',import_id=batch.id,position=1,kind='procurement',sheet='AUTO_OZON_Replenishment',source_line=3,payload={'provider':'ozon','code':'120100','raw':{'N':'8','S':'0'}},issues=[],sku_id=sku,status='review',version=1,resolution={}))
        # Must never appear in proposals or stock responses.
        db.add(Row(tenant_id='demo',import_id=batch.id,position=2,kind='budget',sheet='затраты факт',source_line=3,payload={'name':'PRIVATE SYNTHETIC BANK ROW','raw':{'B':'salary'}},issues=[],sku_id=sku,status='review',version=1,resolution={}))
        db.add(Row(tenant_id='demo',import_id=batch.id,position=3,kind='candidate',sheet='Основной',source_line=3,payload={'name':'Гранола с клюквой 300 грамм','supplier':'Synthetic supplier','moq':'20','shelf_life':'180','cost':'12'},issues=[],sku_id=sku,status='review',version=1,resolution={}))
        db.commit()


def capture(account,day,stock,pages=1,retained=True):
    with Session(app.state.engine) as db:
        job=Job(tenant_id='demo',account_id=account,stream_id='synthetic',kind='stocks',since=day,until=day,status='done',next_attempt_at=now(),pages=pages,updated_at=datetime.combine(day,datetime.min.time(),timezone.utc)+timedelta(hours=10));db.add(job);db.flush()
        if retained:db.add(Page(tenant_id='demo',job_id=job.id,number=0,request_cursor={},next_cursor={},payload=[{'sku':456,'available_stock_count':stock}],payload_hash='a'*64))
        db.commit()


def test_stock_uses_retained_equal_date_capture_and_keeps_discrepancy_separate(client):
    sku,_,ozon=facts(client);day=today()-timedelta(days=1);evidence(sku,day);login(client)
    capture(ozon,today(),999)
    data=client.get('/v2/supply/parameters/stock-check').json()
    assert data['items'][0]['state']=='unknown' and data['items'][0]['api_stock'] is None
    capture(ozon,day,5)
    data=client.get('/v2/supply/parameters/stock-check').json();row=data['items'][0]
    assert row['state']=='mismatch' and row['api_stock']==5 and Decimal(row['source_stock'])==8 and Decimal(row['difference'])==-3
    proposals=client.get('/v2/supply/parameters/suggestions').json()
    assert proposals['items'][0]['confirmed'] is False and proposals['items'][0]['moq']=='20'
    assert 'PRIVATE SYNTHETIC BANK ROW' not in str(data)+str(proposals)
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(Parameter))==0


def test_partial_retained_snapshot_cannot_be_treated_as_zero_stock(client):
    sku,_,ozon=facts(client);day=today()-timedelta(days=1);evidence(sku,day);capture(ozon,day,0,pages=2);login(client)
    row=client.get('/v2/supply/parameters/stock-check').json()['items'][0]
    assert row['state']=='unknown' and row['api_stock'] is None


def test_unmatched_document_article_remains_in_stock_review_queue(client):
    sku,_,_=facts(client);evidence(sku,today());login(client)
    with Session(app.state.engine) as db:
        row=db.scalar(select(Row).where(Row.kind=='procurement'));row.sku_id=None
        row.payload={**row.payload,'name':'Unmatched synthetic item','code':'UNMATCHED'};db.commit()
    data=client.get('/v2/supply/parameters/stock-check').json()
    assert data['summary']['unknown']==1 and data['items'][0]['code']=='UNMATCHED'
    assert data['items'][0]['sku_id'] is None and data['items'][0]['api_stock'] is None
