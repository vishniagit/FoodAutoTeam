"""Daily local maintenance. No marketplace client calls are needed."""
from datetime import timedelta
from hashlib import sha256

from sqlalchemy import delete, or_, select, union
from sqlalchemy.orm import Session

from ..marketing_models import MarketingDailyRun, MarketingPlacement, ShortLink, ShortLinkClick
from ..models import Notification, SKU, now
from .audit import log
from .marketing_links import generate_catalog, local_day, today, transaction_lock

TOMORROW = 'marketing.tomorrow'
OVERDUE = 'marketing.overdue'


def reminders(db, tenant, day):
    tomorrow = day + timedelta(days=1)
    placements = db.scalars(select(MarketingPlacement).where(MarketingPlacement.tenant_id == tenant,
        MarketingPlacement.published_at.is_(None), or_(
            (MarketingPlacement.planned_on == tomorrow) & MarketingPlacement.status.in_(('planned', 'agreed')),
            (MarketingPlacement.planned_on < day) & (MarketingPlacement.status == 'agreed'))))
    created = 0
    notices = {(n.object_ref, n.kind, n.role): n for n in db.scalars(select(Notification).where(
        Notification.tenant_id == tenant, Notification.kind.in_((TOMORROW, OVERDUE))))}
    for row in placements:
        kind, title = ((TOMORROW, 'Выход завтра') if row.planned_on == tomorrow
                       else (OVERDUE, 'Размещение вышло — внесите охват и дату выхода'))
        role = 'person:' + sha256(row.created_by.encode()).hexdigest()[:24]
        notification = notices.get((row.id, kind, role))
        if notification is None:
            db.add(Notification(tenant_id=tenant, kind=kind, object_ref=row.id, role=role,
                                subject=row.created_by, title=f'{title}: {row.title}'[:250]))
        elif local_day(notification.last_event_at) < day and kind == TOMORROW:
            notification.title = f'{title}: {row.title}'[:250]
            notification.event_count += 1
            notification.last_event_at = now()
        else:
            continue
        log(db, {'tenant_id': tenant, 'id': 'system:marketing'}, 'marketing.reminder_sent',
            {'id': row.id, 'kind': kind})
        created += 1
    return created


def tick(engine):
    day = today()
    tenants = union(select(SKU.tenant_id).where(SKU.status == 'active'),
                    select(MarketingPlacement.tenant_id), select(ShortLink.tenant_id)).subquery()
    with Session(engine) as db:
        due = list(db.scalars(select(tenants.c.tenant_id).outerjoin(MarketingDailyRun,
            MarketingDailyRun.tenant_id == tenants.c.tenant_id).where(or_(MarketingDailyRun.day.is_(None),
                                                                       MarketingDailyRun.day < day))))
    result = {'links': 0, 'reminders': 0, 'expired': 0}
    for tenant in due:
        with Session(engine) as db, db.begin():
            transaction_lock(db, tenant)
            run = db.get(MarketingDailyRun, tenant)
            if run and run.day >= day:
                continue
            user = {'tenant_id': tenant, 'id': 'system:marketing'}
            result['links'] += generate_catalog(db, user)['created']
            result['reminders'] += reminders(db, tenant, day)
            expired = db.execute(delete(ShortLinkClick).where(ShortLinkClick.tenant_id == tenant,
                ShortLinkClick.day <= day - timedelta(days=400))).rowcount
            if expired:
                log(db, user, 'marketing.click_retention', {'removed': expired})
                result['expired'] += expired
            if run is None:
                db.add(MarketingDailyRun(tenant_id=tenant, day=day))
            else:
                run.day = day
    return result
