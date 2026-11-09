"""Native concurrent Telegram configuration/claim checks; no network transport."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_postgres import postgres

from apps.api.calculation_models import CalculationRecord as Record
from apps.api.workspace_models import Employee
from apps.api.services import telegram_report as tg, telegram_report_settings as config, telegram_report_delivery as delivery

USER={'id':'owner','tenant_id':'one','roles':['head']}
AT=datetime(2026,11,2,3,30,tzinfo=timezone.utc)
DUE=datetime(2026,11,2,4,30,tzinfo=timezone.utc)


def prepare(engine,monkeypatch):
    monkeypatch.setenv('MARKETPLACE_TENANT_ID','one')
    monkeypatch.setattr(config,'now',lambda:AT)
    monkeypatch.setattr(delivery,'now',lambda:DUE)
    monkeypatch.setattr(config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':'123456:'+'s'*35,'TELEGRAM_REPORT_CHAT_IDS':'-1001:7'})
    with Session(engine) as db:
        db.add(Employee(tenant_id='one',subject='owner',name='Synthetic owner',active=True,roles=['head']));db.commit()


def test_postgres_settings_compare_and_swap_is_serialized(postgres,monkeypatch):
    prepare(postgres,monkeypatch)
    def save(index):
        body=config.SaveSettings(version=0,request_key=uuid4(),title='Variant '+str(index))
        with Session(postgres) as db:
            try:
                value=config.save(db,USER,body);db.commit();return value['version']
            except HTTPException as error:
                db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(save,range(2)))
    assert sorted(results)==[1,409]
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==config.KIND))==1


def test_postgres_concurrent_scheduler_calls_send_once(postgres,monkeypatch):
    prepare(postgres,monkeypatch)
    keys=list(config.destinations('one'))
    with Session(postgres) as db:
        config.save(db,USER,config.SaveSettings(version=0,request_key=uuid4(),enabled=True,targets=keys,providers=['wb']));db.commit()
    report={'since':'2026-11-01','until':'2026-11-01','previous_since':'2026-10-01','previous_until':'2026-10-01',
        'complete':True,'channels':[],'total':{'name':'WB','now':Decimal(100),'before':Decimal(100),'change':0}}
    monkeypatch.setattr(tg,'report',lambda *_args,**_kwargs:report)
    sent=[]
    monkeypatch.setattr(tg,'send',lambda token,target,data,**kwargs:sent.append(target) or 'sendMessage')
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:delivery.tick(postgres),range(2)))
    assert sum(result['sent'] for result in results)==1 and sent==['-1001:7']
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==config.RESULT_KIND))==1


def test_postgres_distinct_anchors_share_one_closed_month_claim(postgres,monkeypatch):
    prepare(postgres,monkeypatch)
    keys=list(config.destinations('one'))
    with Session(postgres) as db:
        config.save(db,USER,config.SaveSettings(version=0,request_key=uuid4(),enabled=True,targets=keys,
            providers=['wb'],period='previous_month',frequency='monthly'))
        db.commit()
    def report(db,tenant,until,*,settings,user):
        window=tg.report_window(until,period=settings.period,comparison_mode=settings.comparison_mode)
        return {'since':str(window.since),'until':str(window.until),'previous_since':str(window.previous_since),
            'previous_until':str(window.previous_until),'complete':True,'channels':[],
            'total':{'name':'WB','now':Decimal(100),'before':Decimal(100),'change':0}}
    monkeypatch.setattr(tg,'report',report)
    sent=[]
    monkeypatch.setattr(tg,'send',lambda token,target,data,**kwargs:sent.append((target,data['until'])) or 'sendMessage')
    def run(anchor):return delivery.run_configured(postgres,'one',until_override=anchor,manual=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(run,[date(2026,10,31),date(2026,11,3)]))
    assert sum(result['sent'] for result in results)==1 and sent==[('-1001:7','2026-10-31')]
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==config.RESULT_KIND))==1
        claims=list(db.scalars(select(Record).where(Record.kind==config.CLAIM_KIND)))
        assert len(claims)==2 and {row.snapshot['until'] for row in claims}=={'2026-10-31'}
