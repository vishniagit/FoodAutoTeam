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


def test_transaction_failure_rolls_back_photo_version_and_audit(evidence):
    _,engine,user=evidence
    with Session(engine) as db:
        service.record(db,user,'receipt-one',receipt_evidence.Record(**body()))
        db.rollback()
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
