"""Real PostgreSQL JSON grouping and incomplete-page gates in isolated schemas."""
from datetime import datetime,timezone
from sqlalchemy.orm import Session
from test_postgres import postgres
from test_wb_finance_v2 import row,DAY
from apps.api.marketplace_work_models import MarketplaceAccount as Account,MarketplaceJob as Job,MarketplaceFact as Fact,MarketplacePage as Page
from apps.api.services.wb_finance_v2 import overview

USER = {'id': 'synthetic-head', 'tenant_id': 'one', 'roles': ['head']}


def prepare(db,status):
    db.add(Account(id='wb-one',tenant_id='one',provider='wb',account_key='synthetic',label='Synthetic WB',secret_ref='not-a-secret'))
    db.add(Job(id='wb-job',tenant_id='one',account_id='wb-one',stream_id='synthetic',kind='finance',since=DAY,until=DAY,status=status,next_attempt_at=datetime.now(timezone.utc),pages=1))
    db.add(Fact(tenant_id='one',account_id='wb-one',job_id='wb-job',kind='finance',source_id='1',external_sku='123',day=DAY,category='unclassified',raw=row(),payload_hash='f'*64))
    db.add(Page(tenant_id='one',job_id='wb-job',number=1,request_cursor={},next_cursor={},payload=[row()],payload_hash='f'*64))
    db.commit()


def test_completed_json_headers_group_and_amounts_reconcile_on_postgres(postgres):
    with Session(postgres) as db:
        prepare(db,'done')
        result=overview(db,USER,since=DAY,until=DAY)
        assert result['ready'] and result['total']['payout']=='700.00'
        assert result['reports'][0]['id']=='101' and result['reports'][0]['rows']==1
        assert result['source']['loaded_rows']==1


def test_saved_postgres_pages_never_bypass_the_completed_job_gate(postgres):
    with Session(postgres) as db:
        prepare(db,'retry')
        result=overview(db,USER,since=DAY,until=DAY)
        assert not result['ready'] and result['total'] is None and result['products']==[]
        assert result['source']['loaded_rows']==1 and result['reports']==[]



def test_cabinet_import_transaction_idempotence_and_report_coverage_on_postgres(postgres):
    import json
    from sqlalchemy import select,func
    from apps.api.services.wb_finance_math import MONEY_FIELDS
    from apps.api.services.wb_finance_import import Manifest,validate,apply
    with Session(postgres) as db:
        db.add(Account(id='cabinet',tenant_id='one',provider='wb',account_key='cabinet',label='Cabinet',secret_ref='none'));db.commit()
        raw={**{key:'0' for key in (*MONEY_FIELDS,'installmentCofinancingAmount','paymentSchedule')},**row()}
        manifest=Manifest(account_id='cabinet',report_id='101',since=DAY,until=DAY,currency='RUB',report_type=1,
            expected_rows=1,expected_payout='700',source_ref='Synthetic cabinet PostgreSQL',full_report_confirmed=True)
        content=json.dumps([raw]).encode()
        _,preview=validate(db,USER,manifest,content,'cabinet.json')
        assert not apply(db,USER,manifest,content,'cabinet.json',preview['preview_hash'])['duplicate'];db.commit()
        assert apply(db,USER,manifest,content,'cabinet.json',preview['preview_hash'])['duplicate'];db.commit()
        assert db.scalar(select(func.count()).select_from(Fact).where(Fact.kind=='finance'))==1
        assert overview(db,USER,report='cabinet:101')['total']['payout']=='700.00'
        assert not overview(db,USER,since=DAY,until=DAY)['ready']


def test_readiness_batch_matches_individual_postgres_json_sales(postgres):
    from datetime import timedelta
    from sqlalchemy import select
    from apps.api.models import SKU,now
    from apps.api.marketplace_work_models import MarketplaceOffer as Offer
    from apps.api.autopilot_schemas import Settings
    from apps.api.services.autopilot_readiness import load_page,offer_state
    with Session(postgres) as db:
        prepare(db,'done')
        account=db.get(Account,'wb-one')
        sku=SKU(id='one',tenant_id='one',code='SYNTHETIC',name='Synthetic',category='A',price=100,cost=20,stock=1,status='active')
        db.add(sku)
        db.flush()
        offer=Offer(tenant_id='one',account_id=account.id,external_sku='123',sku_id=sku.id,
            unit_factor=3,packaging='pack',confirmed_by='head');db.add(offer)
        for number,warehouse,qty in ((1,'Склад WB',5),(2,'Склад продавца',100)):
            db.add(Fact(tenant_id='one',account_id=account.id,job_id='synthetic',kind='sales',source_id=str(number),
                external_sku='123',day=now().date()-timedelta(days=1),category='sale',quantity=qty,raw={'warehouseType':warehouse},payload_hash=str(number)*64))
        db.commit();at=now();settings=Settings()
        expected=offer_state(db,'one',sku,account,offer,settings,at)
        page=load_page(db,'one',[sku],[account],[settings],at)
        assert offer_state(db,'one',sku,account,offer,settings,at,page=page)==expected
        assert expected['snapshot']['sales']['units']==5
