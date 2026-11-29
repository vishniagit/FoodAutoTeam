"""Route a connection request to an employee using local stream status."""
from datetime import timedelta
from urllib.parse import quote

from fastapi import HTTPException
from sqlalchemy import select, update

from ..connectors import ads_search
from ..marketplace_work_models import MarketplaceAccount, MarketplaceStream
from ..models import Task, now
from ..platform_models import PlatformIntegrationOwner
from ..security import permissions
from ..workspace_models import Employee
from . import stream_health, team_assignment
from .audit import log
from .personal_notifications import assigned
from .role_policies import bases_for_codes
from .settings_v2 import KINDS, PROVIDERS
from .sla import utc
from .task_transitions import record_created
from .task_visibility import INTEGRATION_REQUEST_SOURCE as SOURCE

NEEDS = {'key': 'Нужен ключ API', 'subscription': 'Нужна подписка',
         'access': 'Ключ отклонён или ему не хватает прав'}
COOLDOWN = timedelta(days=1)


def stream_href(identity):
    return '/settings?tab=integrations&stream=' + quote(identity, safe='')


def hint(provider, kind, need):
    if provider == 'ozon' and kind in ads_search.OZON_KINDS:
        return 'В кабинете Ozon Performance откройте «Настройки → API» и создайте Client ID и секрет.'
    if provider == 'wb' and kind == 'search_queries':
        return 'Подключите «Джем» в кабинете WB. В разделе «Доступ к API» проверьте категорию «Аналитика» у ключа.'
    if need == 'subscription' and provider == 'ozon':
        return 'Проверьте подписку в кабинете продавца Ozon и права ключа в «Настройки → API-ключи».'
    return None


def team(db, tenant):
    people = db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.active.is_(True))
                        .order_by(Employee.created_at, Employee.id))
    return [(person, sorted(bases_for_codes(db, tenant, person.roles or []))) for person in people]


def responsible(setting, people):
    if setting and setting.employee_id:
        for person, roles in people:
            if person.id == setting.employee_id:
                return person, roles
    for role in ('head', 'admin'):
        for person, roles in people:
            if role in roles:
                return person, roles
    return None, []


def employee(person):
    return {'id': person.id, 'name': person.name} if person else None


def view(db, user):
    tenant = user['tenant_id']
    setting = db.get(PlatformIntegrationOwner, tenant)
    people = team(db, tenant)
    owner, _ = responsible(setting, people)
    return {'version': setting.version if setting else 0,
            'selected_id': setting.employee_id if setting else None,
            'employee': employee(owner),
            'options': sorted((employee(person) for person, _ in people), key=lambda item: (item['name'], item['id']))
            if 'integrations.write' in permissions(user) else []}


def lease(db, tenant):
    team_assignment.lock_team(db, tenant)
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(update(MarketplaceStream).where(False).values(version=MarketplaceStream.version))


def save(db, user, body):
    tenant = user['tenant_id']
    lease(db, tenant)
    setting = db.get(PlatformIntegrationOwner, tenant)
    if body.version != (setting.version if setting else 0):
        raise HTTPException(409, 'Ответственный уже изменился. Обновите страницу.')
    if body.employee_id and not any(person.id == body.employee_id for person, _ in team(db, tenant)):
        raise HTTPException(404, 'Действующий сотрудник не найден')
    previous = setting.employee_id if setting else None
    if previous != body.employee_id:
        if not setting:
            setting = PlatformIntegrationOwner(tenant_id=tenant, version=0)
            db.add(setting)
        setting.employee_id, setting.version = body.employee_id, setting.version + 1
        log(db, user, 'integration.connection_owner_changed',
            {'before': previous, 'employee_id': setting.employee_id, 'version': setting.version})
    db.commit()
    return view(db, user)


def recent(task_id, requested_at, at):
    if task_id and requested_at and utc(requested_at) + COOLDOWN > at:
        return {'task_id': task_id, 'requested_at': utc(requested_at)}


def request(db, user, identity):
    tenant = user['tenant_id']
    lease(db, tenant)
    stream = db.scalar(select(MarketplaceStream).where(MarketplaceStream.tenant_id == tenant,
        MarketplaceStream.id == identity).with_for_update())
    account = db.get(MarketplaceAccount, stream.account_id) if stream else None
    if not account or account.tenant_id != tenant:
        raise HTTPException(404, 'Поток не найден')
    at = now()
    existing = recent(stream.connection_task_id, stream.connection_requested_at, at)
    if existing:
        return {**existing, 'created': False}
    health = stream_health.project(db, tenant, {account.id: account}, [stream], at=at)[identity]
    need = health['connection_need']
    if not need:
        raise HTTPException(409, 'Для этого потока сейчас не требуется подключение')
    owner, roles = responsible(db.get(PlatformIntegrationOwner, tenant), team(db, tenant))
    if not owner or not roles:
        raise HTTPException(409, 'Сначала назначьте ответственного за подключения')
    name = f'{PROVIDERS[account.provider]} · {account.label} · {KINDS.get(stream.kind, stream.kind)}'
    description = '. '.join(filter(None, (NEEDS[need], hint(account.provider, stream.kind, need))))
    task = Task(tenant_id=tenant, title=f'Подключить поток {name}'[:200], role=roles[0], assignee_id=owner.id,
                source=SOURCE, object_ref=stream.id + ':' + at.isoformat(),
                sla_snapshot={'platform': {'description': description}}, created_at=at)
    db.add(task)
    record_created(db, task, mode='domain_condition', source_kind=SOURCE, actor=user['id'], at=at)
    assigned(db, task)
    stream.connection_task_id, stream.connection_requested_at = task.id, at
    log(db, user, 'integration.connection_requested',
        {'stream_id': stream.id, 'task_id': task.id, 'employee_id': owner.id, 'need': need})
    db.commit()
    return {'task_id': task.id, 'requested_at': at, 'created': True}
