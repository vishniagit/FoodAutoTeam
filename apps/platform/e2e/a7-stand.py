"""A7 disposable SQLite stand. No production connections or external network."""
import asyncio
from contextlib import asynccontextmanager
from datetime import date, timedelta
from decimal import Decimal
import os
from pathlib import Path
import socket
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith('/tmp/codex-A7-')
base.mkdir(parents=True, exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///'+str(base/'browser.db'), PLATFORM_MODE='true', DEMO_MODE='false',
    AUTO_MIGRATE='false', WEB_ORIGIN=os.environ.get('A7_WEB_ORIGIN', 'http://127.0.0.1:13176'), COOKIE_SECURE='false',
    TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def blocked(*args, **kwargs):
    raise AssertionError('A7 stand must never connect to other services')


socket.socket.connect = blocked
socket.create_connection = blocked
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Base, SKU, Task, now
from apps.api.workspace_models import Employee
from apps.api.local_account_models import LocalAccount
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceFact as MPFact, MarketplaceStream as Stream
from apps.api.marketplace_work_models import MarketplaceJob as Job
from apps.api.report_models import FactSKUDay as Fact, FACT_METRICS, BITS
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics
from apps.api.services import platform_snapshots as snapshots
from apps.api.platform_snapshot_models import PlatformReadSnapshot as Snapshot

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread':False})
Base.metadata.create_all(engine)
END = date(2026, 10, 31)
START = END-timedelta(days=125)
with Session(engine) as db:
    if not db.get(LocalAccount, 'a7-head'):
        for short, role in [('head','head'),('manager','marketplace_manager')]:
            db.add(LocalAccount(id='a7-'+short, tenant_id='a7', login='a7-'+short, roles=[role], password_hash=hash_password('A7-fixture-only')))
            db.add(Employee(id='employee-'+short, tenant_id='a7', subject='local:a7-'+short, name='Проверка A7 '+short, roles=[role]))
        db.add(Task(id='a7-task', tenant_id='a7', title='Проверить запас товаров', role='marketplace_manager', status='open', source='manual'))
        for pi, provider in enumerate(('wb','ozon','ym')):
            account = 'a7-'+provider
            db.add(Account(id=account, tenant_id='a7', provider=provider, account_key='fixture', label=provider, secret_ref='unused'))
            db.add(Stream(interval_minutes=60, next_run_at=now(), tenant_id='a7', account_id=account, kind='stocks', enabled=True, last_success_at=now()))
            db.add(Stream(interval_minutes=60, next_run_at=now(), tenant_id='a7', account_id=account, kind='prices', enabled=True, last_success_at=now()))
            db.add(Job(id='a7-job-'+provider, tenant_id='a7', account_id=account, kind='sales', status='done', since=START, until=END, stream_id='a7-sales-'+provider, next_attempt_at=now()))
            for i in range(3):
                sku = f'{provider}-sku-{i}'
                db.add(SKU(id=sku, tenant_id='a7', code=f'A7-{pi}-{i}', name=['Батончик с фундуком', 'Мармелад без сахара', 'Протеиновое печенье'][i]+' · '+provider.upper(), category='Еда', status='active', stock=30, price=100, cost=30))
                db.add(Offer(id='offer-'+sku, tenant_id='a7', account_id=account, external_sku=sku, sku_id=sku, unit_factor=1, confirmed_by='fixture'))
                db.add(MPFact(job_id='a7-job-'+provider, payload_hash='a7-fixture', tenant_id='a7', account_id=account, external_sku=sku, source_id='stock-'+sku, kind='stocks', category='quantity', warehouse='Склад', quantity=[20,1000,70][i], day=END, raw={}))
                for dayindex in range(126):
                    day = START+timedelta(days=dayindex)
                    week = max(0, (day-(END-timedelta(days=90))).days//7)
                    price = 100 if week < 3 else 110 if week < 8 else 90
                    units = ([10,3,1][i] if week < 3 else [8,3,1][i] if week < 8 else [11,3,1][i])
                    values = {m:Decimal(0) for m in FACT_METRICS}
                    values.update(revenue=units*price, revenue_operational=units*price, units=units, cogs=units*30, profit_known=units*30, ads=10, returns=1 if dayindex%13==0 else 0)
                    db.add(MPFact(job_id='a7-job-'+provider, payload_hash='a7-fixture', tenant_id='a7', account_id=account, external_sku=sku, source_id=f'sale-{sku}-{day}', kind='sales', category='sale', day=day, quantity=units, amount=units*price, raw={'priceWithDisc':price,'finishedPrice':price}))
                    db.add(Fact(tenant_id='a7', day=day, provider=provider, account_id=account, sku_id=sku, offer=sku, grain='offer', complete_mask=sum(BITS.values()), seller_units=units, seller_amount=units*price, buyer_amount=units*price, **values))
                    if provider == 'wb':
                        db.add(MPFact(job_id='a7-job-'+provider, payload_hash='a7-fixture', tenant_id='a7', account_id=account, external_sku=sku, source_id=f'ads-{sku}-{day}', kind='ads', category='campaign-'+sku, day=day, amount=50, quantity=2, raw={'sum_price':400,'views':100,'clicks':8}))
                    if dayindex % 20 == 0:
                        db.add(MPFact(job_id='a7-job-'+provider, payload_hash='a7-fixture', tenant_id='a7', account_id=account, external_sku=sku, source_id=f'review-{sku}-{day}', kind='reviews', category='review', day=day, quantity=2, raw={'text':'Упаковка повреждена, невкусный товар','createdDate':str(day)+'T12:00:00Z'}))
            for dayindex in range(126):
                day=START+timedelta(days=dayindex)
                db.add(Fact(tenant_id='a7', day=day, provider=provider, account_id=account, offer='', grain='provider', complete_mask=sum(BITS.values()), seller_units=0, seller_amount=0, buyer_amount=0, **{m:Decimal(0) for m in FACT_METRICS}))
        db.commit()

# Warm known screen keys through the real ACL/lease/publication path. Cold-key
# behavior is covered by pytest; screenshots should show the completed result.
from apps.api.services import insights_v3, insight_analyses
for short in ('head', 'manager'):
    with Session(engine) as db:
        user = snapshots.current_actor(db, 'local:a7-'+short, 'a7')
        params = insights_v3.parameters(db, user)
    for kind, values in [('insights', params), ('insight_analyses', {k:params[k] for k in ('since','until','provider')} | {'threshold':90}),
                         ('insight_analyses', {'since':'2026-08-01','until':'2026-10-31','provider':'wb','threshold':90})]:
        pk=snapshots.enqueue(engine,user,kind,values)
        snapshots.refresh(engine,pk)


async def pump():
    while True:
        if (base/'stop-api').exists():
            server.should_exit = True
            return
        with Session(engine) as db:
            pending=[(r.tenant_id,r.kind,r.key) for r in db.scalars(select(Snapshot).where(Snapshot.requested_at.is_not(None)))]
        for pk in pending:
            try:
                await asyncio.to_thread(snapshots.refresh,engine,pk)
            except Exception as error:
                print('A7 snapshot:',type(error).__name__,flush=True)
        await asyncio.sleep(.2)


@asynccontextmanager
async def lifespan(app):
    app.state.engine=engine
    app.state.request_limiter=RequestLimiter(config_from_env({}))
    app.state.request_metrics=RequestMetrics()
    task=asyncio.create_task(pump())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        engine.dispose()


app.router.lifespan_context=lifespan
if __name__ == '__main__':
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=int(os.environ.get('A7_API_PORT', '13177')),access_log=False,log_level='warning'))
    server.run()
