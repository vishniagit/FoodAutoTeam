"""Roll the weekly draft forward and send private in-platform reminders."""
from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..committee_models import CommitteeMeeting, CommitteePolicy
from ..domains.business_calendar import calendar_for
from ..models import Notification, now
from . import committee_meetings as meetings
from .committee_common import lock_tenant, rows
from .sla import utc


def reminder_day(db, meeting):
    calendar = calendar_for(db, meeting.tenant_id)
    overrides = {str(entry['date']): entry['working'] for entry in calendar['overrides']}
    day = utc(meeting.starts_at).astimezone(ZoneInfo(meeting.timezone)).date() - timedelta(days=1)
    while not overrides.get(day.isoformat(), day.weekday() in calendar['workweek']):
        day -= timedelta(days=1)
    return day


def tick(engine):
    with Session(engine) as db:
        tenants = list(db.scalars(select(CommitteePolicy.tenant_id).distinct()))
    reminders = 0
    instant = now()
    for tenant in tenants:
        with Session(engine) as db:
            lock_tenant(db, tenant)
            actor = {'tenant_id': tenant, 'id': 'system:committee'}
            meetings.ensure_weekly_draft(db, actor)
            scheduled = rows(CommitteeMeeting, tenant).where(
                CommitteeMeeting.state == 'scheduled', CommitteeMeeting.starts_at > instant,
                CommitteeMeeting.starts_at <= instant + timedelta(days=14))
            for meeting in list(db.scalars(scheduled)):
                local_day = instant.astimezone(ZoneInfo(meeting.timezone)).date()
                if local_day < reminder_day(db, meeting):
                    continue
                previous = db.scalar(rows(Notification, tenant).where(
                    Notification.kind == 'committee.reminder', Notification.object_ref == meeting.id,
                    Notification.resolved_at.is_(None)).limit(1))
                if previous is None:
                    meetings.notify(db, meeting, 'committee.reminder', 'Скоро заседание ассортиментного комитета')
                    meetings.audit(db, actor, 'reminder_sent', meeting)
                    reminders += 1
            from .committee_launch import local_today, reconcile_previous_decisions
            from .committee_launch_reviews import auto_capture
            reconcile_previous_decisions(db, actor)
            auto_capture(db, actor, local_today(db, tenant))
            db.commit()
    return {'processed': len(tenants), 'reminders': reminders}
