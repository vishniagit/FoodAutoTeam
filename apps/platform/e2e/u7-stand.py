"""Disposable U7 API. Synthetic data only; all outbound socket calls are forbidden."""
import os
import sys
import socket
import threading
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith('/tmp/codex-U7-')
base.mkdir(parents=True, exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///'+str(base/'browser.db'), PLATFORM_MODE='true', DEMO_MODE='false',
    AUTO_MIGRATE='false', WEB_ORIGIN='http://127.0.0.1:13174', COOKIE_SECURE='false',
    TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def blocked(*args, **kwargs):
    raise AssertionError('U7 fixture must never connect to other services')


socket.socket.connect = blocked
socket.create_connection = blocked
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Base, Task, SKU, Audit, now
from apps.api.workspace_models import Employee
from apps.api.local_account_models import LocalAccount
from apps.api.services.local_auth import hash_password
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(LocalAccount, 't1-head'):
        for role, name in [('head','Анна Руководитель'), ('marketplace_manager','Мария Менеджер'), ('designer','Денис Дизайнер'), ('admin','Администратор')]:
            db.add(LocalAccount(id='t1-'+role, tenant_id='t1', login='t1-'+role, roles=[role], password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
            db.add(Employee(id='employee-'+role, tenant_id='t1', subject='local:t1-'+role, name=name, roles=[role]))
        db.add(SKU(id='t1-sku', tenant_id='t1', code='SLIM-01', name='Протеиновый батончик', category='Еда', stock=10, price=120, cost=50, status='active'))
        for identity, role, title, due in [('t1-review','marketplace_manager','Проверить карточку товара',now()+timedelta(days=1)),
            ('t1-designer','designer','Подготовить инфографику',now()+timedelta(days=2)),
            ('t1-overdue','marketplace_manager','Проверить описание',now()-timedelta(days=2)),
            ('t1-none','head','Обсудить задачи недели',None)]:
            db.add(Task(id=identity, tenant_id='t1', title=title, role=role, source='manual', status='open', object_ref='t1-sku', assignee_id='employee-'+role, due_at=due))
            db.add(Audit(tenant_id='t1', actor='local:t1-head', action='task.created', detail={'id':identity}))
        for index in range(8):
            db.add(Task(id='t1-rule-'+str(index), tenant_id='t1', title=f'Нет в наличии на OZON: батончик {index+1}', role='marketplace_manager', source='v2.s2', status='open', object_ref='t1-sku:'+str(index), due_at=now()-timedelta(days=3), priority='high'))
        db.add(SKU(id='t1-idle', tenant_id='t1', code='SLIM-02', name='Гранола ягодная', category='Еда', stock=0, price=250, cost=90, status='active'))
        db.add(SKU(id='t1-paused', tenant_id='t1', code='SLIM-03', name='Сезонный набор', category='Еда', stock=0, price=350, cost=100, status='paused', status_reason='season', status_note='Вернуть к сезону', resume_on=now().date()))
        db.add(SKU(id='t1-archived', tenant_id='t1', code='SLIM-04', name='Батончик классический', category='Еда', stock=0, price=110, cost=45, status='archived', status_reason='discontinued'))
        db.add(SKU(id='t1-draft', tenant_id='t1', code='SLIM-05', name='Новая гранола', category='Еда', stock=0, price=270, cost=90, status='draft'))
        from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceOffer
        from apps.api.report_models import FactSKUDay
        from apps.api.report_models import FACT_METRICS, BITS
        db.add(MarketplaceAccount(id='u7-wb', tenant_id='t1', provider='wb', account_key='fixture', label='WB', secret_ref='unused'))
        identities = [('t1-sku', 'SLIM-01'), ('t1-paused', 'SLIM-03'), ('t1-archived', 'SLIM-04')]
        for identity, code in identities:
            db.add(MarketplaceOffer(id='offer-'+identity, tenant_id='t1', account_id='u7-wb', external_sku=code, sku_id=identity, unit_factor=1, confirmed_by='local:t1-head'))
        for offset in range(70):
            day = (now()-timedelta(days=offset+1)).date()
            db.add(FactSKUDay(tenant_id='t1', day=day, provider='wb', account_id='u7-wb', sku_id=None, offer='', grain='provider', complete_mask=sum(BITS.values()), **{key: 0 for key in FACT_METRICS}))
            for identity, code in identities:
                values = {key: 0 for key in FACT_METRICS}
                values.update(revenue=40, revenue_operational=40, units=1, cogs=20, profit_known=20)
                db.add(FactSKUDay(tenant_id='t1', day=day, provider='wb', account_id='u7-wb', sku_id=identity, offer=code, grain='offer', complete_mask=sum(BITS.values()), **values))
        db.commit()


# The home screen reads queued insights. Warm only this synthetic projection,
# through the existing pure computation, without starting any worker.
from fastapi.encoders import jsonable_encoder
from apps.api.services import insights_v3, platform_snapshots
from apps.api.platform_snapshot_models import PlatformReadSnapshot
with Session(engine) as db:
    for role in ('head', 'marketplace_manager', 'designer', 'admin'):
        user = platform_snapshots.current_actor(db, 'local:t1-' + role, 't1')
        params = insights_v3.parameters(db, user)
        pk, acl = platform_snapshots.identity(db, user, 'insights', params)
        row = db.get(PlatformReadSnapshot, pk)
        if row is None:
            row = PlatformReadSnapshot(tenant_id=pk[0], kind=pk[1], key=pk[2], subject=user['id'], access_key=acl, params=params)
            db.add(row)
        row.payload = jsonable_encoder(insights_v3.compute(db, user, **params))
        row.computed_at = now()
        row.watermark = platform_snapshots.watermark(db, 't1', 'insights')
        row.requested_at = None
    db.commit()


@asynccontextmanager
async def lifespan(app):
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    yield
    engine.dispose()


app.router.lifespan_context = lifespan
if __name__ == '__main__':
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=13175, access_log=False, timeout_graceful_shutdown=3))
    def stop():
        while not (base/'stop-api').exists(): time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=stop, daemon=True).start()
    server.run()
