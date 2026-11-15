"""F3 acceptance: selected stand tables copied read-only into disposable SQLite.

Only the three stand login hashes are copied; no marketplace, Telegram or AI
executor runs. Both the database and temporary process belong to F3.
"""
import os
import socket
from pathlib import Path
from sqlalchemy import create_engine, select, text, Table, MetaData
from sqlalchemy.orm import Session
from tests.platform_autopilot_browser_fixture import stand_environment


def create_app():
    target=Path(os.environ['F3_BROWSER_DATABASE'])
    assert str(target).startswith('/tmp/codex-F3-')
    os.environ.update(DATABASE_URL='sqlite:///'+str(target),DEMO_MODE='false',PLATFORM_MODE='true',
        AUTO_MIGRATE='false',TELEGRAM_REPORT_MENU_ENABLED='false',AUTOPILOT_LIVE_WRITES='false',AUTOPILOT_LIVE_KINDS='')
    from apps.api.main import app
    from apps.api.database import migrate
    from apps.api.models import Base, SKU, Task, now
    from apps.api.local_account_models import LocalAccount
    from apps.api.workspace_models import Employee
    from apps.api.workspace_v2_models import WorkspaceProductDetail
    from apps.api.mp_action_models import MPAction
    from tests.mp_actions.samples import payload
    engine=create_engine(os.environ['DATABASE_URL'])
    migrate(engine)
    source=create_engine(stand_environment()['DATABASE_URL'],hide_parameters=True)
    names=('skus','product_policies','business_calendars','tasks','employees','workspace_product_details',
        'approval_templates','approvals','approval_decisions','mp_actions','marketplace_accounts','marketplace_offers',
        'workspace_signal_rules','workspace_task_templates','workspace_task_schedules','task_transition_facts')
    with source.connect() as conn,engine.begin() as destination:
        conn.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY'))
        for name in names:
            if name not in Base.metadata.tables:continue
            remote=Table(name,MetaData(),autoload_with=conn)
            rows=[dict(row) for row in conn.execute(select(remote)).mappings()]
            if rows: destination.execute(Base.metadata.tables[name].insert(),rows)
        with Session(bind=conn) as db:
            accounts=list(db.scalars(select(LocalAccount).where(LocalAccount.login.in_(['stand-head','stand-manager','stand-designer']))))
            rows=[{column.name:getattr(account,column.name) for column in LocalAccount.__table__.columns} for account in accounts]
            assert len(rows)==3
            destination.execute(LocalAccount.__table__.insert(),rows)
    source.dispose()
    with Session(engine) as db:
        from apps.api.services import task_deadline_retune
        for tenant in db.scalars(select(Task.tenant_id).distinct()):
            planned=task_deadline_retune.plan(db,tenant)
            task_deadline_retune.apply(db,{'id':'migration:F3-browser-copy','tenant_id':tenant},planned)
        db.commit()
        manager=db.scalar(select(LocalAccount).where(LocalAccount.login=='stand-manager'))
        tenant=manager.tenant_id
        person=db.scalar(select(Employee).where(Employee.tenant_id==tenant,Employee.subject=='local:'+manager.id))
        if person is None:
            person=Employee(tenant_id=tenant,subject='local:'+manager.id,name='F3 менеджер',roles=['marketplace_manager'],active=True)
            db.add(person);db.flush()
        sku=db.scalar(select(SKU).where(SKU.tenant_id==tenant,SKU.status=='active').order_by(SKU.id))
        assert sku is not None
        detail=db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id==tenant,WorkspaceProductDetail.sku_id==sku.id))
        if detail is None:detail=WorkspaceProductDetail(tenant_id=tenant,sku_id=sku.id);db.add(detail)
        detail.photo_url='/api/f3-test-photo.svg'
        for index in range(3):
            db.add(Task(id=f'f3-browser-task-{index}',tenant_id=tenant,title=f'F3 проверка карточки {index+1}',role='marketplace_manager',
                source='manual',assignee_id=person.id,status='in_progress',due_at=now()))
        body=payload('wb','card_update');body['sku_id']=sku.id;body['external_sku']='999999999999'
        body['before']['card']['title']='Прежнее название'
        body['card']['title']='Новое название для проверки F3'
        from apps.api.connectors.mp_actions import action_type
        adapter=action_type('wb','card_update',body)
        db.add(MPAction(id='f3-browser-action',tenant_id=tenant,provider='wb',kind='card_update',subject=sku.id,payload=body,
            preview={'before':body['before'],'after':adapter.desired(),'validation_errors':[],'validation_warnings':[]},
            request=adapter.build_request().dump(),response={},status='draft',created_by='system:f3-fixture'))
        db.commit()
    engine.dispose()
    @app.get('/f3-test-photo.svg')
    def photo():
        from fastapi import Response
        return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect x="12" y="8" width="40" height="48" rx="6" fill="#187253"/><text x="32" y="38" text-anchor="middle" fill="white">F3</text></svg>',media_type='image/svg+xml')
    original=socket.socket.connect
    def local_only(sock,address):
        if isinstance(address,tuple) and address[0] not in ('127.0.0.1','localhost','::1'):
            raise AssertionError('F3 browser fixture blocks external transport')
        return original(sock,address)
    socket.socket.connect=local_only
    return app
