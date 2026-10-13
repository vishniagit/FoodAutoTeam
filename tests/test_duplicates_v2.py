"""Duplicate products: found by name or barcode, merged by moving offers."""
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer


def add_pair(db):
    account=db.scalar(select(Account).where(Account.tenant_id=='demo'))
    if not account:
        account=Account(tenant_id='demo',provider='wb',account_key='test-dup',label='Тест',secret_ref='none');db.add(account);db.flush()
    keep=SKU(tenant_id='demo',code='9900000001',name='Тестовая каша с яблоком',category='Каши',stock=0,price=Decimal(0),cost=Decimal(0),channels=['WB'],status='active')
    copy=SKU(tenant_id='demo',code='КАШАТЕСТ',name='Тестовая  каша с яблоком',category='Каши',stock=0,price=Decimal(0),cost=Decimal(0),channels=['WB'],status='archived')
    db.add_all([keep,copy]);db.flush()
    db.add(Offer(tenant_id='demo',account_id=account.id,external_sku='dup-1',article='КАШАТЕСТ',name='Каша',barcodes=[],sku_id=copy.id))
    db.commit();return keep.id,copy.id


def test_duplicates_found_and_merged(client):
    with Session(app.state.engine) as db:keep_id,copy_id=add_pair(db)
    login(client);pairs=client.get(f'/v2/products/{keep_id}/duplicates').json()['items']
    assert len(pairs)==1 and pairs[0]['target']['id']==keep_id and pairs[0]['source']['id']==copy_id and pairs[0]['reasons']==['одинаковое название']
    flags={p['id']:p['attention'] for p in client.get('/v2/products?problem=duplicate&limit=1000').json()['items']}
    assert flags[keep_id][-1]['key']=='duplicate'
    pair=pairs[0]
    body={'source_id':copy_id,'target_id':keep_id,'source_version':pair['source']['version'],'target_version':pair['target']['version']}
    login(client,'buyer');assert client.post('/v2/products/merge',json=body).status_code==403
    login(client);r=client.post('/v2/products/merge',json=body);assert r.status_code==200,r.text
    assert r.json()['moved']==1
    with Session(app.state.engine) as db:
        assert db.scalar(select(Offer.sku_id).where(Offer.external_sku=='dup-1'))==keep_id
        assert db.get(SKU,copy_id).status=='archived'
    assert client.get(f'/v2/products/{keep_id}/duplicates').json()['items']==[]
    # A second click with the old versions is refused instead of merging twice.
    assert client.post('/v2/products/merge',json=body).status_code==409
    assert client.post('/v2/products/merge',json={**body,'source_id':keep_id,'target_id':copy_id}).status_code in (409,422)
