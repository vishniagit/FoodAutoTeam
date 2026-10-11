import base64
from datetime import date
from decimal import Decimal
import hashlib
import struct
import zlib

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from apps.api import security
from apps.api.attachment_models import Attachment
from apps.api.domains import attachments, receipt_evidence
from apps.api.models import Audit, Base, SKU
from apps.api.receipt_evidence_models import ReceiptEvidence
from apps.api.services import receipt_evidence as service
from apps.api.workspace_models import PurchaseOrder, Receipt


def png():
    def chunk(kind, value):
        return struct.pack('>I', len(value))+kind+value+struct.pack('>I', zlib.crc32(kind+value)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',32,32,8,2,0,0,0))+chunk(b'IDAT',zlib.compress((b'\0'+b'\0'*96)*32))+chunk(b'IEND',b'')


def body(**extra):
    return {'receipt_version':1,'sku_version':1,'idempotency_key':'manual-001','note':'Synthetic manual observation',
        'barcode':'4006381333931','file_name':'photo.png','mime_type':'image/png','content_base64':base64.b64encode(png()).decode(),**extra}


@pytest.fixture
def evidence():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for tenant in ('one','two'):
            db.add(SKU(id='sku-'+tenant,tenant_id=tenant,code='SKU-'+tenant,name='Synthetic',category='Other',ean='4006381333931',stock=100,price=Decimal('987.65'),cost=Decimal('765.43')))
            db.add(PurchaseOrder(id='order-'+tenant,tenant_id=tenant,supplier_id='supplier',sku_id='sku-'+tenant,quantity=10,unit_cost=Decimal('765.43'),expected_on=date(2030,1,1)))
            db.add(Receipt(id='receipt-'+tenant,tenant_id=tenant,order_id='order-'+tenant,received=10,defective=2,remaining=8,expires_on=date(2031,1,1),lot='manual-lot',note='Synthetic'))
        db.commit()
    app=FastAPI();app.state.engine=engine;app.include_router(receipt_evidence.router);app.include_router(attachments.router)
    user={'id':'test','tenant_id':'one','roles':['head'],'demo':False}
    app.dependency_overrides[security.actor]=lambda:user
    with TestClient(app) as client:yield client,engine,user
    engine.dispose()


PATH='/receipt-evidence/receipt-one'


def counts(engine):
    with Session(engine) as db:
        return tuple(db.scalar(select(func.count()).select_from(model)) for model in (ReceiptEvidence,Attachment,Audit))


@pytest.mark.parametrize('role',security.ROLES)
def test_actual_permissions_all_roles(evidence,role):
    client,_,user=evidence;user['roles']=[role]
    read='procurement.read' in security.permissions(user);write='procurement.write' in security.permissions(user)
    assert client.get(PATH).status_code==(200 if read else 403)
    assert client.post(PATH+'/barcode-preview',json={'barcode':'4006381333931'}).status_code==(200 if read else 403)
    assert client.post(PATH+'/record',json=body()).status_code==(201 if write else 403)


@pytest.mark.parametrize('barcode,state', [('4006381333931','matched'),('5901234123457','mismatch'),('4006381333932','invalid'),('','invalid'),('４００６３８１３３３９３１','invalid'),('01(4006381333931)','invalid'),('4006381333931 ','invalid')])
def test_readonly_barcode_precise_validation_no_writes(evidence,barcode,state):
    client,engine,_=evidence
    result=client.post(PATH+'/barcode-preview',json={'barcode':barcode})
    assert result.status_code==200 and result.json()['state']==state
    assert result.json()['dry_run'] and not result.json()['external_verified']
    assert counts(engine)==(0,0,0)
    assert client.get(PATH).json()['context']['receipt_version']==1


def test_record_download_snapshot_and_true_replay_after_source_changes(evidence):
    client,engine,user=evidence
    result=client.post(PATH+'/record',json=body());assert result.status_code==201,result.text
    item=result.json()['evidence'];snapshot=item['snapshot']
    assert snapshot['receipt_version']==2 and snapshot['sku_version']==1 and snapshot['barcode_verified']
    assert not snapshot['external_verified'] and not snapshot['stock_movement']
    download=client.get(PATH+'/photos/'+item['attachment_id']+'/download')
    assert download.status_code==200 and download.content==png()
    assert download.headers['cache-control']=='no-store' and download.headers['x-content-type-options']=='nosniff'
    assert 'attachment;' in download.headers['content-disposition'] and 'sandbox' in download.headers['content-security-policy']
    listing=client.get(PATH);assert '765.43' not in listing.text and '987.65' not in listing.text and 'content_base64' not in listing.text
    with Session(engine) as db:
        receipt=db.get(Receipt,'receipt-one');sku=db.get(SKU,'sku-one')
        assert (receipt.received,receipt.defective,receipt.remaining,sku.stock)==(10,2,8,100)
        receipt.version=3;sku.version=2;sku.ean='5901234123457';db.commit()
    replay=client.post(PATH+'/record',json=body());assert replay.status_code==200 and replay.json()['evidence']==item
    assert client.post(PATH+'/record',json=body(note='Different observation')).status_code==409
    assert client.post(PATH+'/record',json=body(idempotency_key='new-key')).status_code==409
    assert counts(engine)==(1,1,1)
    user['roles']=['viewer'];assert client.post(PATH+'/record',json=body()).status_code==403


@pytest.mark.parametrize('changes',[{'barcode':'5901234123457'}, {'receipt_version':True}, {'sku_version':'1'}, {'extra':'unknown'}, {'file_name':'../photo.png'}, {'mime_type':'image/svg+xml'}, {'content_base64':'bad!!!'}, {'content_base64':base64.b64encode(b'fake jpeg').decode(),'file_name':'photo.jpg','mime_type':'image/jpeg'}, {'note':'   '}, {'file_name':None}])
def test_invalid_record_atomic_no_state_change(evidence,changes):
    client,engine,_=evidence
    result=client.post(PATH+'/record',json=body(**changes));assert result.status_code==422,result.text
    assert counts(engine)==(0,0,0) and client.get(PATH).json()['context']['receipt_version']==1


def test_no_empty_evidence_missing_ean_photo_only_and_sku_cas(evidence):
    client,engine,_=evidence
    minimal={'receipt_version':1,'sku_version':1,'idempotency_key':'manual-001','note':'Synthetic manual observation'}
    assert client.post(PATH+'/record',json=minimal).status_code==422
    with Session(engine) as db:sku=db.get(SKU,'sku-one');sku.ean='';sku.version=2;db.commit()
    assert client.post(PATH+'/barcode-preview',json={'barcode':'4006381333931'}).json()['reason']=='sku_ean_missing'
    assert client.post(PATH+'/record',json=body(barcode=None)).status_code==409
    result=client.post(PATH+'/record',json=body(barcode=None,sku_version=2));assert result.status_code==201,result.text
    assert not result.json()['evidence']['snapshot']['barcode_verified']


def test_tenant_receipt_chain_and_generic_attachment_denied(evidence):
    client,engine,user=evidence
    assert client.get('/receipt-evidence/receipt-two').status_code==404
    assert client.post('/receipt-evidence/receipt-two/record',json=body()).status_code==404
    result=client.post(PATH+'/record',json=body()).json()['evidence'];identity=result['attachment_id']
    assert client.get('/attachments/'+identity+'/download').status_code==404
    assert client.get('/attachments/receipt/receipt-one').status_code==404
    assert client.post('/attachments/receipt/receipt-one',json={'object_version':2,'file_name':'photo.png','mime_type':'image/png','content_base64':body()['content_base64']}).status_code==404
    user['tenant_id']='two';assert client.get('/receipt-evidence/receipt-two/photos/'+identity+'/download').status_code==404
    user['tenant_id']='one'
    with Session(engine) as db:db.get(PurchaseOrder,'order-one').sku_id='sku-two';db.commit()
    assert client.get(PATH).status_code==404
    assert client.get(PATH+'/photos/'+identity+'/download').status_code==404


def test_bounded_evidence_duplicate_blob_and_immutable_rows(evidence,monkeypatch):
    client,engine,_=evidence
    first=client.post(PATH+'/record',json=body()).json()['evidence']
    second=client.post(PATH+'/record',json=body(receipt_version=2,idempotency_key='manual-002'));assert second.status_code==201
    assert second.json()['evidence']['attachment_id']==first['attachment_id'] and counts(engine)==(2,1,2)
    monkeypatch.setattr(service,'MAX_ITEMS',2)
    assert client.post(PATH+'/record',json=body(receipt_version=3,idempotency_key='manual-003')).status_code==422
    assert client.post(PATH+'/record',json=body()).status_code==200
    with Session(engine) as db:
        row=db.get(ReceiptEvidence,first['id']);row.note='Edited'
        with pytest.raises(ValueError,match='append-only'):db.flush()
        db.rollback();row=db.get(ReceiptEvidence,first['id']);db.delete(row)
        with pytest.raises(ValueError,match='append-only'):db.flush()
        db.rollback()


def test_transaction_failure_rolls_back_photo_version_and_audit(evidence):
    _,engine,user=evidence
    with Session(engine) as db:
        service.record(db,user,'receipt-one',receipt_evidence.Record(**body()))
        db.rollback()
    assert counts(engine)==(0,0,0)
    with Session(engine) as db:assert db.get(Receipt,'receipt-one').version==1


def test_photo_checksum_failure_and_finance_projection(evidence):
    client,engine,_=evidence;queries=[]
    def capture(_conn,_cursor,statement,_parameters,_context,_many):queries.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:assert client.get(PATH).status_code==200
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert not any('skus.cost' in q or 'skus.price' in q or 'purchase_orders.unit_cost' in q for q in queries)
    item=client.post(PATH+'/record',json=body()).json()['evidence']
    with Session(engine) as db:db.get(Attachment,item['attachment_id']).data=b'corrupted';db.commit()
    assert client.get(PATH+'/photos/'+item['attachment_id']+'/download').status_code==409


def test_audit_failure_rolls_back_all_evidence(evidence,monkeypatch):
    client,engine,_=evidence
    def fail(*_args,**_kwargs):raise RuntimeError('Synthetic audit failure')
    monkeypatch.setattr(service,'log',fail)
    with pytest.raises(RuntimeError,match='Synthetic audit failure'):
        client.post(PATH+'/record',json=body())
    assert counts(engine)==(0,0,0)
    with Session(engine) as db:assert db.get(Receipt,'receipt-one').version==1


def test_concurrent_same_key_atomic_and_retry(evidence,tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi import HTTPException
    _,original,user=evidence
    engine=create_engine('sqlite:///'+(tmp_path/'receipt.db').as_posix(),connect_args={'check_same_thread':False,'timeout':10})
    Base.metadata.create_all(engine)
    with Session(original) as source,Session(engine) as target:
        for model in (SKU,PurchaseOrder,Receipt):
            for row in source.scalars(select(model)):
                target.add(model(**{col.name:getattr(row,col.name) for col in model.__table__.columns}))
        target.commit()
    barrier=Barrier(2);original_context=service.context
    def synced(db,tenant,identity,*,lock=False):
        result=original_context(db,tenant,identity,lock=lock)
        if not lock and not db.info.get('initial_seen'):
            db.info['initial_seen']=True;barrier.wait(timeout=5)
        return result
    monkeypatch.setattr(service,'context',synced)
    def attempt():
        with Session(engine) as db:
            try:
                result=service.record(db,user,'receipt-one',receipt_evidence.Record(**body()));db.commit()
                return 'replay' if result['replayed'] else 'created'
            except HTTPException as error:
                db.rollback();assert error.status_code==409;return 'conflict'
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:attempt(),range(2)))
        assert results.count('created')==1 and set(results)<= {'created','conflict','replay'}
        assert counts(engine)==(1,1,1)
        monkeypatch.setattr(service,'context',original_context)
        with Session(engine) as db:
            assert service.record(db,user,'receipt-one',receipt_evidence.Record(**body()))['replayed']
            assert db.get(Receipt,'receipt-one').version==2 and db.get(SKU,'sku-one').stock==100
    finally:engine.dispose()


def test_barcode_only_anonymous_and_bounded_input(evidence):
    client,engine,_=evidence
    payload=body();[payload.pop(key) for key in ('file_name','mime_type','content_base64')]
    result=client.post(PATH+'/record',json=payload);assert result.status_code==201
    assert result.json()['evidence']['attachment_id'] is None and counts(engine)==(1,0,1)
    assert client.post(PATH+'/barcode-preview',json={'barcode':'a'*201}).status_code==422
    assert client.post(PATH+'/record',json=body(receipt_version=2,note='a'*2001,idempotency_key='new-key')).status_code==422
    assert client.post(PATH+'/record',json=body(receipt_version=2,content_base64='a'*(receipt_evidence.MAX_ENCODED+1),idempotency_key='new-key')).status_code==422
    assert counts(engine)==(1,0,1)
    client.app.dependency_overrides.clear();assert client.get(PATH).status_code==401


def test_competing_sku_revision_after_preview_is_atomically_rejected(evidence,monkeypatch):
    client,engine,_=evidence;original=service.context
    def competing(db,tenant,identity,*,lock=False):
        result=original(db,tenant,identity,lock=lock)
        if lock:
            with Session(engine) as other:
                row=other.get(SKU,'sku-one');row.version=2;row.ean='5901234123457';other.commit()
        return result
    monkeypatch.setattr(service,'context',competing)
    response=client.post(PATH+'/record',json=body());assert response.status_code==409
    assert counts(engine)==(0,0,0)
    with Session(engine) as db:assert db.get(Receipt,'receipt-one').version==1


def test_evidence_guard_keeps_sku_revision_and_timestamp(evidence):
    client,engine,_=evidence
    with Session(engine) as db:before=db.get(SKU,'sku-one').updated_at
    assert client.post(PATH+'/record',json=body()).status_code==201
    with Session(engine) as db:
        sku=db.get(SKU,'sku-one');assert sku.version==1 and sku.updated_at==before
