from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from apps.api.main import app  # Registers all domain metadata.
from apps.api.models import Base, Notification, Rule, SKU, Task
from apps.api.calendar_models import BusinessCalendar
from apps.api.workspace_models import PurchaseOrder, Receipt
from apps.api.services.sla import calculate_work_elapsed, halfway_reached, deadline_for_task
from apps.api.services.automation import check_overdue, run_rule
from apps.api.domains.business_calendar import calculate_deadline

UTC = timezone.utc
START = datetime(2026, 10, 2, 14, tzinfo=UTC)  # Friday 17:00 Moscow.
CONFIG = dict(version=1, timezone='Europe/Moscow', workweek=[0,1,2,3,4],
              start_minute=540, end_minute=1080, overrides=[])


@pytest.fixture
def db(tmp_path):
    engine = create_engine('sqlite:///' + str(tmp_path/'sla.db'))
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def task(db, **values):
    row = Task(tenant_id=values.pop('tenant_id', 'one'), title='SLA test', role='buyer',
        created_at=START, due_at=START+timedelta(hours=4), **values)
    db.add(row); db.flush()
    return row


def business_task(db, minutes=120):
    due = calculate_deadline(CONFIG, START, minutes)['due_at']
    row = Task(tenant_id='one', title='Business task', role='buyer', created_at=START,
        due_at=due, sla_snapshot=dict(basis='business_minutes', work_minutes=minutes,
            calendar=CONFIG, started_at=START.isoformat(), due_at=due.isoformat()))
    db.add(row); db.flush()
    return row


def notices(db):
    db.flush()
    return db.scalars(select(Notification)).all()


def test_work_minutes_skip_weekend_and_before_opening():
    assert calculate_work_elapsed(CONFIG, START, datetime(2026,10,5,6,tzinfo=UTC)) == 60
    assert calculate_work_elapsed(CONFIG, START, datetime(2026,10,5,6,30,tzinfo=UTC)) == 90


def test_work_minutes_holiday_and_weekend_override():
    config = {**CONFIG, 'overrides': [dict(date='2026-10-03',working=True,reason='shift'),
                                    dict(date='2026-10-05',working=False,reason='holiday')]}
    assert calculate_work_elapsed(config, START, datetime(2026,10,6,6,tzinfo=UTC)) == 600


def test_work_minutes_utc_and_partial_seconds():
    config = {**CONFIG, 'timezone':'UTC'}
    start = datetime(2026,10,2,8,59,30,tzinfo=UTC)
    assert calculate_work_elapsed(config,start,datetime(2026,10,2,9,0,30,tzinfo=UTC)) == .5


def test_elapsed_negative_interval_is_zero():
    assert calculate_work_elapsed(CONFIG, START, START-timedelta(seconds=1)) == 0


@pytest.mark.parametrize('bad', [dict(timezone='invalid'),dict(workweek=[0,0]),dict(end_minute=540)])
def test_bad_frozen_calendar_rejected(bad):
    with pytest.raises(ValueError): calculate_work_elapsed({**CONFIG,**bad}, START,START+timedelta(hours=1))


def test_horizon_and_naive_input_fail_explicitly():
    with pytest.raises(ValueError,match='горизонт'): calculate_work_elapsed(CONFIG,START,START+timedelta(days=366))
    with pytest.raises(ValueError,match='пояс'): calculate_work_elapsed(CONFIG,START.replace(tzinfo=None),START)


def test_business_halfway_exact_boundary_and_no_stale_notice(db):
    row = business_task(db)
    assert not halfway_reached(row,START+timedelta(minutes=59,seconds=59))
    assert halfway_reached(row,START+timedelta(minutes=60))
    assert halfway_reached(row,datetime(2026,10,4,12,tzinfo=UTC))
    assert not halfway_reached(row,row.due_at)


def test_calendar_changes_do_not_change_existing_halfway(db):
    row = business_task(db)
    db.add(BusinessCalendar(tenant_id='one',version=2,workweek=[0],start_minute=600,end_minute=660))
    db.flush()
    assert halfway_reached(row,START+timedelta(hours=1))


@pytest.mark.parametrize('snapshot', [dict(basis='unknown'),dict(basis='business_minutes'),
    dict(basis='business_minutes',work_minutes=True,calendar=CONFIG,started_at=START.isoformat())])
def test_malformed_snapshot_does_not_invent_legacy_halfway(db,snapshot):
    row = task(db,sla_snapshot=snapshot)
    assert not halfway_reached(row,START+timedelta(hours=3))


def test_snapshot_due_tampering_disables_halfway(db):
    row=business_task(db); row.due_at+=timedelta(hours=1)
    assert not halfway_reached(row,START+timedelta(hours=1))


def test_legacy_naive_storage_has_correct_midpoint(db):
    row=task(db); db.commit(); db.expire_all()
    assert row.created_at.tzinfo is None
    assert not halfway_reached(row,START+timedelta(hours=1,minutes=59))
    assert halfway_reached(row,START+timedelta(hours=2))


def test_halfway_notification_deduplicates_and_resolves_on_close(db):
    row=task(db)
    assert check_overdue(db,'one',START+timedelta(hours=2))==1
    assert check_overdue(db,'one',START+timedelta(hours=3))==0
    assert [n.kind for n in notices(db)]==['task.halfway']
    row.status='done'
    assert check_overdue(db,'one',START+timedelta(hours=3))==0
    assert notices(db)[0].resolved_at is not None
    row.status='open'
    assert check_overdue(db,'one',START+timedelta(hours=3))==0


def test_overdue_preserves_strict_boundary_and_does_not_backfill_halfway(db):
    row=task(db)
    assert check_overdue(db,'one',row.due_at)==0
    assert check_overdue(db,'one',row.due_at+timedelta(microseconds=1))==2
    assert {n.kind for n in notices(db)}=={'task.overdue','task.escalation'}


def test_role_change_resolves_old_halfway_and_notifies_new_role(db):
    row=task(db)
    check_overdue(db,'one',START+timedelta(hours=2)); db.flush()
    row.role='finance'
    assert check_overdue(db,'one',START+timedelta(hours=3))==1
    old,new=sorted(notices(db),key=lambda n:n.role)
    assert old.role=='buyer' and old.resolved_at
    assert new.role=='finance' and not new.resolved_at
    row.role='buyer'
    assert check_overdue(db,'one',START+timedelta(hours=3))==0


def test_tenant_isolation_and_closed_task_no_notifications(db):
    task(db); task(db,tenant_id='two'); task(db,status='cancelled')
    assert check_overdue(db,'two',START+timedelta(hours=2))==1
    assert {n.tenant_id for n in notices(db)}=={'two'}


def test_deadline_default_then_saved_calendar_snapshot(db):
    due,snapshot=deadline_for_task(db,'one',START)
    assert due==datetime(2026,10,5,14,tzinfo=UTC)
    assert snapshot['basis']=='business_minutes' and snapshot['calendar']['version']==0
    db.add(BusinessCalendar(tenant_id='one',version=1,**{k:v for k,v in CONFIG.items() if k!='version'}));db.flush()
    due,snapshot=deadline_for_task(db,'one',START)
    assert due==datetime(2026,10,5,14,tzinfo=UTC)
    assert snapshot['work_minutes']==540 and snapshot['calendar']['version']==1


def test_impossible_saved_calendar_does_not_silently_fallback(db):
    db.add(BusinessCalendar(tenant_id='one',version=1,workweek=[0],start_minute=540,end_minute=541));db.flush()
    with pytest.raises(ValueError,match='горизонт'): deadline_for_task(db,'one',START,480)


def test_stock_rule_excludes_quarantine_and_expiry_without_auto_closing_inconsistent(db):
    sku=SKU(tenant_id='one',code='x',name='x',category='food',stock=100,price=10,cost=2,channels=[],status='active')
    rule=Rule(tenant_id='one',kind='stock_low',enabled=True,threshold=90)
    db.add_all([sku,rule]);db.flush()
    order=PurchaseOrder(tenant_id='one',supplier_id='synthetic',sku_id=sku.id,quantity=100,unit_cost=2,expected_on=START.date())
    db.add(order);db.flush()
    lot=Receipt(tenant_id='one',order_id=order.id,remaining=20,received=20,defective=0,
        expires_on=START.date()+timedelta(days=5),lot='q',note='',quarantined=True)
    db.add(lot);db.flush()
    user=dict(id='system:test',tenant_id='one')
    assert run_rule(db,rule,user,START)['created']==1
    assert sku.stock==100
    row=db.scalar(select(Task).where(Task.source=='stock_low'))
    assert row.sla_snapshot['basis']=='business_minutes'
    lot.quarantined=False
    assert run_rule(db,rule,user,START)['closed']==1
    lot.expires_on=START.date()
    assert run_rule(db,rule,user,START)['created']==1
    lot.expires_on=START.date()+timedelta(days=5)
    lot.remaining=120  # physical reconciliation required, even with available stock 100.
    assert run_rule(db,rule,user,START)['closed']==0


def test_stock_rule_saved_calendar_creates_frozen_sla(db):
    db.add(BusinessCalendar(tenant_id='one',version=1,**{k:v for k,v in CONFIG.items() if k!='version'}))
    db.add(SKU(tenant_id='one',code='x',name='x',category='food',stock=0,price=10,cost=2,channels=[],status='active'))
    rule=Rule(tenant_id='one',kind='stock_low',enabled=True,threshold=1);db.add(rule);db.flush()
    assert run_rule(db,rule,dict(id='system:test',tenant_id='one'),START)['created']==1
    row=db.scalar(select(Task))
    assert row.sla_snapshot['calendar']['version']==1
    assert row.due_at==datetime(2026,10,5,14)  # SQLite stored UTC.


def test_notification_and_task_changes_rollback_together(db):
    row=task(db);db.commit()
    assert check_overdue(db,'one',START+timedelta(hours=2))==1
    db.flush();db.rollback()
    assert notices(db)==[]
    assert check_overdue(db,'one',START+timedelta(hours=2))==1


def test_closed_task_resolves_halfway_overdue_and_escalation(db):
    row=task(db)
    check_overdue(db,'one',START+timedelta(hours=2))
    check_overdue(db,'one',START+timedelta(hours=5))
    assert len(notices(db))==3
    row.status='cancelled'
    assert check_overdue(db,'one',START+timedelta(hours=6))==0
    assert all(n.resolved_at for n in notices(db))


def test_overdue_role_change_resolves_old_role_and_retains_head(db):
    row=task(db)
    assert check_overdue(db,'one',START+timedelta(hours=5))==2
    row.role='finance'
    assert check_overdue(db,'one',START+timedelta(hours=6))==1
    rows=notices(db)
    assert next(n for n in rows if n.role=='buyer').resolved_at
    assert not next(n for n in rows if n.role=='head').resolved_at


def test_no_positive_legacy_sla_no_halfway(db):
    row=task(db);row.due_at=START-timedelta(minutes=1)
    assert not halfway_reached(row,START-timedelta(seconds=30))
