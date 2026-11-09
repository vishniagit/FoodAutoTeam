"""Create notification browser fixtures in a new, disposable SQLite database."""
import argparse
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sqlalchemy import create_engine, delete
from sqlalchemy.orm import Session
from apps.api.main import seed
from apps.api.database import migrate
from apps.api.digest_models import DigestDelivery
from apps.api.models import Approval, ApprovalTemplate, Notification, Task, now
from apps.api.local_account_models import LocalAccount
from apps.api.services.local_auth import hash_password
from apps.api.workspace_models import Employee


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    destination = parser.parse_args().database.resolve()
    owned_root = ROOT / 'artifacts' / 'notifications' / 'runtime'
    if destination.exists() or not destination.is_relative_to(owned_root):
        raise SystemExit('Use a new database below artifacts/notifications/runtime only')
    destination.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine('sqlite:///' + str(destination))
    migrate(engine)
    with Session(engine) as db:
        seed(db)
        db.execute(delete(Notification))
        password = hash_password('Synthetic-notifications-preview-2026')
        instant = now()
        for project in (viewport + '-' + scenario
                        for viewport in ('desktop', 'mobile-320', 'mobile-390')
                        for scenario in ('cards', 'read', 'navigate', 'bulk', 'error')):
            tenant = 'notification-preview-' + project
            for person in ('a', 'b'):
                identity = 'notify-' + project + '-' + person
                db.add(LocalAccount(id=identity, tenant_id=tenant, login=identity,
                                    roles=['head'], password_hash=password, active=True))
                db.add(Employee(tenant_id=tenant, name='Проверка уведомлений ' + person.upper(),
                                subject='local:' + identity, roles=['head'], active=True))
            for index in range(29):
                identity = 'notify-' + project + '-task-' + str(index)
                created = instant - timedelta(minutes=index * 30)
                title = ('Проверить остатки набора «Завтрак» на складе и уточнить дату следующей поставки'
                         if index == 0 else 'Проверить поставку № ' + str(index + 1))
                db.add(Task(id=identity, tenant_id=tenant, title=title, role='head',
                            source='manual', status='open', priority='high' if index == 0 else 'normal',
                            due_at=instant + timedelta(days=index - 2)))
                db.add(Notification(id=identity + '-notice', tenant_id=tenant, role='head',
                                    kind='task.overdue' if index < 3 else 'task.discussion',
                                    object_ref=identity, title='Нужно внимание: ' + title,
                                    event_count=3 if index == 0 else 1,
                                    created_at=created, last_event_at=created))
            template = ApprovalTemplate(id='notify-' + project + '-template', tenant_id=tenant,
                                        name='Учебное согласование', roles=['head'], mode='sequential')
            approval_id = 'notify-' + project + '-approval'
            db.add(template)
            db.add(Approval(id=approval_id, tenant_id=tenant, title='Бюджет закупки на ноябрь',
                            description='Учебная заявка на проверку перехода из панели',
                            requester='local:notify-' + project + '-a', requester_roles=['head'],
                            template_id=template.id, route=['head'], mode='sequential',
                            object_type='proposal', status='pending'))
            db.add(Notification(id=approval_id + '-notice', tenant_id=tenant, role='head',
                                kind='approval.waiting', object_ref=approval_id + ':0',
                                title='Требуется согласование: бюджет закупки на ноябрь',
                                created_at=instant - timedelta(minutes=4),
                                last_event_at=instant - timedelta(minutes=4)))
            digest_id = 'notify-' + project + '-digest-source'
            db.add(DigestDelivery(id=digest_id, tenant_id=tenant, role='head', policy_id='synthetic',
                                  policy_version=1, frequency='daily', window_key='2026-11-05',
                                  timezone='Europe/Moscow', period_start=instant - timedelta(days=3),
                                  period_end=instant - timedelta(days=2), as_of=instant - timedelta(days=2),
                                  counts={'open': 29}, links=[], financials={}, scope_hash='a' * 64,
                                  source_hash='b' * 64, notification_id='notify-' + project + '-digest'))
            db.add(Notification(id='notify-' + project + '-digest', tenant_id=tenant,
                                role='head', kind='digest.daily', object_ref=digest_id,
                                title='Сводка дня: задачи и события команды',
                                created_at=instant - timedelta(days=2),
                                last_event_at=instant - timedelta(days=2)))
        db.commit()
    engine.dispose()
    print('Synthetic notification fixture created; no external delivery or worker')


if __name__ == '__main__':
    main()
