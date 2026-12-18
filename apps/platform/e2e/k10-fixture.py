"""Disposable K10 SQLite stand; synthetic data, no outbound connections or workers."""
import os
import sys
import socket
import threading
import time
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
base = Path(os.environ['TMPDIR']).resolve()
assert str(base).startswith(('/tmp/codex-K10-', '/tmp/codex-R10-'))
origin = os.environ.get('PLATFORM_TEST_ORIGIN', 'http://127.0.0.1:13184')
port = int(os.environ.get('PLATFORM_TEST_API_PORT', '13185'))
base.mkdir(parents=True, exist_ok=True)
os.environ.update(DATABASE_URL='sqlite:///' + str(base / 'browser.db'), PLATFORM_MODE='true', DEMO_MODE='false',
    AUTO_MIGRATE='false', MARKETPLACE_TENANT_ID='k10', WEB_ORIGIN=origin, COOKIE_SECURE='false',
    TELEGRAM_REPORT_MENU_ENABLED='false', AUTOPILOT_LIVE_WRITES='false', AUTOPILOT_LIVE_KINDS='')


def blocked(*args, **kwargs):
    raise AssertionError('K10 fixture must never connect to other services')


socket.socket.connect = blocked
socket.create_connection = blocked
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import Base, Task, SKU, Audit, now
from apps.api.workspace_models import Employee
from apps.api.local_account_models import LocalAccount
from apps.api.automation_models import CompanyTaskType, Automation, AutomationRun
from apps.api.custom_models import CustomField
from apps.api.services.local_auth import hash_password
from apps.api.services import task_transitions
from apps.api.services.request_limits import RequestLimiter, config_from_env
from apps.api.services.request_metrics import RequestMetrics

engine = create_engine(os.environ['DATABASE_URL'], connect_args={'check_same_thread': False})
Base.metadata.create_all(engine)
with Session(engine) as db:
    if not db.get(LocalAccount, 'k10-head'):
        for role, name in [('head', 'Анна Руководитель'), ('marketplace_manager', 'Мария Менеджер')]:
            db.add(LocalAccount(id='k10-' + role, tenant_id='k10', login='k10-' + role,
                roles=[role], password_hash=hash_password(os.environ["SLIMTEAM_FIXTURE_PASSWORD"])))
            db.add(Employee(id='employee-' + role, tenant_id='k10', subject='local:k10-' + role, name=name, roles=[role]))
        db.add(SKU(id='k10-sku', tenant_id='k10', code='SLIM-01', name='Протеиновый батончик', category='Еда', stock=10, price=120, cost=50))
        db.add(CompanyTaskType(id='k10-type', tenant_id='k10', code='c_launch', name='Запуск акции', role='marketplace_manager',
            priority='high', due_days=3, checklist=['Выбрать товары', 'Согласовать цены'], stages=['Подготовка', 'Запущена', 'Итоги'], created_by='local:k10-head'))
        db.add(CompanyTaskType(id='k10-other-type', tenant_id='k10', code='c_design', name='Дизайн карточки', role='head',
            priority='normal', checklist=[], stages=['Макет', 'Согласование'], created_by='local:k10-head'))
        for field_id, label, kind, scope in [('project', 'Проект', 'text', None), ('campaign', 'Бюджет акции', 'number', 'c_launch'), ('design', 'Макет утверждён', 'bool', 'c_design')]:
            db.add(CustomField(id=field_id, tenant_id='k10', entity='task', key=field_id, label=label, type=kind, scope=scope, created_by='local:k10-head'))
        db.add(CustomField(id='product-field', tenant_id='k10', entity='product', key='season', label='Сезон', type='select', options=['Зима', 'Лето'], created_by='local:k10-head'))
        for index, stage in enumerate(['Подготовка', 'Запущена', 'Итоги']):
            task = Task(id=f'k10-task-{index}', tenant_id='k10', title=['Подготовить ноябрьскую акцию', 'Проверить цены акции', 'Подвести итоги акции'][index],
                role='marketplace_manager', source='manual', status='open', object_ref='k10-sku', assignee_id='employee-marketplace_manager',
                type_code='c_launch', stage=stage, priority='high' if index == 0 else 'normal', due_at=now() + timedelta(days=index + 1),
                checklist=[{'key': 'step_1', 'label': 'Выбрать товары', 'done': False}])
            db.add(task)
            task_transitions.record_created(db, task, mode='manual', source_kind='task.manual_creation', actor='local:k10-head')
            db.add(Audit(tenant_id='k10', actor='local:k10-head', action='task.created', detail={'id': task.id}))
        db.add(Automation(id='k10-rule', tenant_id='k10', name='Срочное → руководителю', trigger='task.created',
            conditions=[{'field': 'priority', 'op': 'eq', 'value': 'high'}], actions=[{'type': 'notify', 'roles': ['head'], 'text': 'Срочная задача: {title}'}],
            active=True, run_count=2, last_run_at=now() - timedelta(hours=1), created_by='local:k10-head', last_error='Роль получателя больше недоступна'))
        db.add(AutomationRun(tenant_id='k10', automation_id='k10-rule', event_key='task:fixture:1', status='failed', detail={'error': 'Роль получателя больше недоступна'}))
        db.add(AutomationRun(tenant_id='k10', automation_id='k10-rule', event_key='task:fixture:2', status='done', detail={'notified': ['head']}))
        db.commit()


@asynccontextmanager
async def lifespan(app):
    app.state.engine = engine
    app.state.request_limiter = RequestLimiter(config_from_env({}))
    app.state.request_metrics = RequestMetrics()
    # The shell visits home before the requested sweep route. Prepare its real
    # read projections locally; no worker loop or connector is started.
    from fastapi import HTTPException
    from sqlalchemy import select
    from apps.api.services import platform_snapshots, insights_v3, insight_analyses
    from apps.api.platform_snapshot_models import PlatformReadSnapshot
    for role in ('head', 'marketplace_manager'):
        for reader in (insights_v3.read, insight_analyses.read):
            with Session(engine) as db:
                user = platform_snapshots.current_actor(db, 'local:k10-' + role, 'k10')
                try:
                    reader(db, user)
                except HTTPException as error:
                    if error.status_code != 503:
                        raise
    with Session(engine) as db:
        keys = [(r.tenant_id, r.kind, r.key) for r in db.scalars(select(PlatformReadSnapshot)).all()
                if r.kind in ('insights', 'insight_analyses')]
    for key in keys:
        platform_snapshots.refresh(engine, key)
    yield
    engine.dispose()


app.router.lifespan_context = lifespan
if __name__ == '__main__':
    import uvicorn
    server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, access_log=False, timeout_graceful_shutdown=3))
    def stop():
        while not (base / 'stop-api').exists():
            time.sleep(.2)
        server.should_exit = True
    threading.Thread(target=stop, daemon=True).start()
    server.run()
