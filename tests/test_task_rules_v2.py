"""Priority and deadline of rule tasks, steadier rules S3 and S13, and the rules report."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_api import client,login
from test_marketplace_work import setup
from apps.api.main import app
from apps.api.models import SKU, Task, now
from apps.api.workspace_models import Review
from apps.api.workspace_v2_models import WorkspaceSignalRule as Rule
from apps.api.marketplace_work_models import MarketplaceStream as Stream, MarketplaceAccount as Account, MarketplaceJob as Job
from apps.api.services import workspace_signals
from apps.api.services.workspace_signals import run, retune, drops
from apps.api.services.operations import exception_task, resolve_task
from apps.api.services.sla import utc


def rule(db,code,config=None):
    r=db.scalar(select(Rule).where(Rule.tenant_id=='demo',Rule.code==code)) or Rule(tenant_id='demo',code=code,config=config or {})
    r.mode='active';db.add(r);db.flush();return r


def test_rule_task_takes_the_rules_priority_and_rises_with_the_case(client, monkeypatch):
    # Friday 16:00 Moscow + one 9-hour working day ends Monday at 16:00.
    monkeypatch.setattr('apps.api.services.operations.now', lambda: datetime(2026,11,13,13,tzinfo=timezone.utc))
    with Session(app.state.engine) as db:
        sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo').limit(1))
        db.add(Review(tenant_id='demo',channel='WB',source_id='r-3',sku_id=sku.id,text='Суховато',rating=3,status='new',safety_flag=False))
        r=rule(db,'S6',{'rating':3});assert run(db,r)['created']>=1
        ref=db.scalar(select(Review.id).where(Review.source_id=='r-3'))
        task=db.scalar(select(Task).where(Task.source=='v2.s6',Task.object_ref==ref))
        # A 3★ review is normal priority, due in one working day.
        assert task.priority=='normal' and utc(task.due_at)==datetime(2026,11,16,13,tzinfo=timezone.utc)
        db.execute(update(Review).where(Review.source_id=='r-3').values(safety_flag=True));db.flush()
        result=run(db,r);db.flush();db.refresh(task)
        assert result['raised']==1 and task.priority=='high' and task.title.startswith('Безопасность продукта!')
        db.rollback()


def test_retune_counts_deadlines_from_the_rules_working_days(client):
    with Session(app.state.engine) as db:
        start=datetime(2026,11,14,0,tzinfo=timezone.utc)
        card=Task(tenant_id='demo',source='v2.s9',object_ref='wb:1',title='Исправить карточку',role='product_manager',priority='high',due_at=start+timedelta(days=1),created_at=start)
        manual=Task(tenant_id='demo',source='manual',object_ref='x',title='Своя задача',role='buyer',priority='high',due_at=start+timedelta(days=1),created_at=start)
        db.add_all([card,manual]);db.flush()
        assert retune(db,'demo')>=1 and retune(db,'demo')==0
        db.refresh(card);db.refresh(manual)
        # Card errors have 5 working days; other tasks are left alone.
        assert utc(card.due_at)==datetime(2026,11,20,15,tzinfo=timezone.utc)
        assert utc(manual.due_at)==start+timedelta(days=1)
        db.rollback()


def test_sales_drop_task_closes_only_well_below_the_threshold(client,monkeypatch):
    changes={}
    monkeypatch.setattr(workspace_signals,'weekly_changes',lambda db,tenant,skus,today:changes)
    monkeypatch.setattr('apps.api.services.causes_v2.drop_causes',lambda db,user,items:{})
    with Session(app.state.engine) as db:
        skus=list(db.scalars(select(SKU).where(SKU.tenant_id=='demo').limit(4)))
        r=Rule(tenant_id='demo',code='S3',config={'drop_percent':30,'min_units':10})
        for s,after in zip(skus,(40,60,80,90)):
            changes[s.id]={'before':Decimal(100),'after':after,'channels':[('wb',Decimal(100),after)],'all_empty':False}
        active,known=drops(db,r,skus,None)
        # −60 % is high priority, −40 % the rule's own; −20 % holds an open task; −10 % closes it.
        assert active[skus[0].id][1]=='high' and active[skus[1].id][1] is None
        assert skus[2].id not in active and skus[2].id not in known and skus[3].id in known


def test_request_limit_is_not_a_task_even_when_the_load_goes_stale(client,monkeypatch):
    setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        streams={(a.provider,s.kind):s for s,a in db.execute(select(Stream,Account).join(Account,Account.id==Stream.account_id))}
        for s in streams.values():s.enabled=True;s.error=None;s.last_success_at=now()
        for key,error in ((('wb','reviews'),'Площадка ограничила запросы. Повторите через 2 мин.'),(('wb','sales'),'Ключ отклонён или не имеет права на чтение отчёта.')):
            s=streams[key];s.error=error
            db.add(Job(tenant_id='demo',account_id=s.account_id,stream_id=s.id,kind=s.kind,since=now().date(),until=now().date(),status='failed',next_attempt_at=now()))
        r=rule(db,'S13')
        assert run(db,r)['created']==1
        titles=[t.title for t in db.scalars(select(Task).where(Task.source=='marketplace_sync',Task.status!='done'))]
        assert titles==['Исправить загрузку WB · продажи: Ключ отклонён или не имеет права на чтение отчёта.']
        # A quota wait remains a wait even after the source has gone stale.
        streams['wb','reviews'].last_success_at=now()-timedelta(days=1);db.flush()
        assert run(db,r)['created']==0
        db.rollback()


def test_rules_report_shows_stuck_jumpy_and_off_rules(client):
    with Session(app.state.engine) as db:
        for code in ('S9','S13','S8'):rule(db,code)
        db.execute(update(Rule).where(Rule.tenant_id=='demo',Rule.code=='S16').values(mode='disabled'))
        for i in range(3):
            t=exception_task(db,'demo','v2.s9',f'card{i}','Исправить карточку','product_manager','normal',5);t.due_at=now()-timedelta(hours=1)
        # 12 sync tasks that closed by themselves, a few minutes apart: jumpy.
        for i in range(12):exception_task(db,'demo','marketplace_sync',f'st{i}','Исправить загрузку','admin');db.flush();resolve_task(db,'demo','marketplace_sync',f'st{i}')
        # 25 mapping tasks closed in one go: a mass closing, not jumps.
        for i in range(25):exception_task(db,'demo','marketplace_mapping',f'of{i}','Сопоставить товар','product_manager');db.flush();resolve_task(db,'demo','marketplace_mapping',f'of{i}')
        db.commit()
    login(client);r=client.get('/v2/team/rules');assert r.status_code==200,r.text
    d=r.json();rows={i['code']:i for i in d['items']}
    assert rows['S9']['hints']==['stuck'] and rows['S9']['overdue']==3 and rows['S9']['unassigned']==3 and rows['S9']['days']==5
    assert rows['S13']['hints']==['jumpy'] and rows['S13']['by_rule']==12 and rows['S13']['within_day']==12 and rows['S13']['median_hours']==0
    assert rows['S8']['mass']==25 and rows['S8']['closed']==0 and 'jumpy' not in rows['S8']['hints']
    assert 'off' in rows['S16']['hints'] and d['items'][0]['code']=='S9' and d['total']['by_people']==0


def review_task(db,source_id,rating=3):
    sku=db.scalar(select(SKU).where(SKU.tenant_id=='demo').limit(1))
    db.add(Review(tenant_id='demo',channel='WB',source_id=source_id,sku_id=sku.id,text='Так себе',rating=rating,status='new',safety_flag=False));db.flush()
    return db.scalar(select(Review.id).where(Review.source_id==source_id))


def test_rule_does_not_set_again_a_task_a_person_just_closed(client):
    from apps.api.services.task_transitions import change_status
    with Session(app.state.engine) as db:
        ref=review_task(db,'r-quiet');r=rule(db,'S6',{'rating':3});run(db,r);db.flush()
        task=db.scalar(select(Task).where(Task.source=='v2.s6',Task.object_ref==ref))
        change_status(db,task,task.version,'cancelled',mode='manual',source_kind='task.manual_status',actor='u1');db.flush()
        # Cancelled by a person while the review still waits: not set again.
        result=run(db,r);assert result['held']>=1 and not db.scalar(select(Task).where(Task.source=='v2.s6',Task.object_ref==ref,Task.status=='open'))
        # 15 days later the case still lasts: the task is set again.
        run(db,r,now()+timedelta(days=15));db.flush()
        again=db.scalar(select(Task).where(Task.source=='v2.s6',Task.object_ref==ref,Task.status=='open'))
        assert again is not None
        # «Done» by a person waits the rule's own deadline (1 day for S6).
        change_status(db,again,again.version,'done',mode='manual',source_kind='task.manual_status',actor='u1');db.flush()
        assert run(db,r)['held']>=1
        db.rollback()


def test_rule_tasks_go_to_the_least_busy_employee_with_the_role(client):
    from apps.api.workspace_models import Employee
    with Session(app.state.engine) as db:
        anna=Employee(tenant_id='demo',name='Анна',subject='anna',roles=['marketplace_manager'],active=True)
        boris=Employee(tenant_id='demo',name='Борис',subject='boris',roles=['marketplace_manager'],active=True)
        # Without a login nobody could work the task: never assigned.
        ghost=Employee(tenant_id='demo',name='Без входа',subject=None,roles=['marketplace_manager'],active=True)
        db.add_all([anna,boris,ghost]);db.flush()
        db.add(Task(tenant_id='demo',source='manual',object_ref='m',title='Своя',role='marketplace_manager',priority='normal',due_at=now(),assignee_id=anna.id))
        waiting=exception_task(db,'demo','v2.s6','old-ref','Старая задача','marketplace_manager','normal',1);db.flush()
        ref=review_task(db,'r-assign');r=rule(db,'S6',{'rating':3})
        result=run(db,r);db.flush()
        new=db.scalar(select(Task).where(Task.source=='v2.s6',Task.object_ref==ref))
        # Anna already has a task: the open one goes to Boris, the new one to Anna.
        assert result['assigned']>=2 and waiting.assignee_id==boris.id and new.assignee_id in (anna.id,boris.id)
        assert {waiting.assignee_id,new.assignee_id}=={anna.id,boris.id} and ghost.id not in {waiting.assignee_id,new.assignee_id}
        db.rollback()
