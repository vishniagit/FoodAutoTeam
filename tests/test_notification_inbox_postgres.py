"""Native inbox SQL, monotonic receipt races and event/read serialization."""
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import select
from sqlalchemy.orm import Session
from test_postgres import postgres as postgres
from test_notification_inbox import TENANT, seed_supported, task_notice

from apps.api.models import Notification, NotificationRead, now
from apps.api.services import notification_inbox as inbox

USER={'id':'alice','tenant_id':TENANT,'roles':['head'],'demo':False}


def mark(engine,identity,count):
    with Session(engine) as db:
        result=inbox.mark_read(db,USER,inbox.ReadInput(items=[{'id':identity,'seen_event_count':count}]))
        db.commit();return result


def test_native_concurrent_receipts_are_monotonic_and_personal(postgres):
    with Session(postgres) as db:
        notice=task_notice(db,'native');notice.event_count=10;db.commit();identity=notice.id
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda count:mark(postgres,identity,count),[9,3]))
    assert all(result['unread_count']==1 for result in results)
    with Session(postgres) as db:
        assert db.scalar(select(NotificationRead.seen_event_count))==9
        assert db.get(Notification,identity).read_at is None
        assert inbox.summary(db,{**USER,'id':'bob'})['unread_count']==1


def test_native_new_event_and_old_read_leave_new_event_unread(postgres):
    with Session(postgres) as db:
        identity=task_notice(db,'event-race').id;db.commit()
    def produce():
        with Session(postgres) as db:
            row=db.scalar(select(Notification).where(Notification.id==identity).with_for_update())
            row.event_count+=1;row.last_event_at=now();db.commit()
    with ThreadPoolExecutor(max_workers=2) as pool:
        writes=[pool.submit(produce),pool.submit(mark,postgres,identity,1)]
        for write in writes:write.result()
    with Session(postgres) as db:
        assert db.get(Notification,identity).event_count==2
        assert db.scalar(select(NotificationRead.seen_event_count))==1
        assert inbox.summary(db,USER)['unread_count']==1


def test_native_every_kind_predicate_and_json_lookup_is_portable(postgres):
    with Session(postgres) as db:seed_supported(db);db.commit()
    admin={**USER,'roles':['admin']}
    with Session(postgres) as db:
        cursor, rows = None, []
        while True:
            page = inbox.listing(db, admin, state='all', limit=11, cursor=cursor)
            rows.extend(page['items'])
            cursor = page['next_cursor']
            if not cursor:
                break
        assert len(rows)==len({row['id'] for row in rows})==40
        assert {row['kind'] for row in rows}==set(inbox.SUPPORTED_KINDS)
        assert [row['href'] for row in rows if row['kind'] == 'system.health'] == [inbox.SYSTEM_LINK]
        assert inbox.summary(db,admin)['unread_count']==40
