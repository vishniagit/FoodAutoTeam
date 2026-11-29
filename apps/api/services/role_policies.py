"""Tenant role policies, previews and audited CAS writes. No external I/O."""
import re
from uuid import uuid4
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator
from sqlalchemy import select, update
from ..role_policy_models import RolePolicy
from ..models import Audit, OIDCSession, now
from ..workspace_models import Employee
from ..local_account_models import LocalAccount
from ..security import ROLES, PERMISSIONS, effective_roles, permissions, enabled_actor
from . import access_policy as pure
from .audit import log
from .team_assignment import lock_team

CONFLICT = 'Настройки изменились. Обновите страницу'
PROTECTED = {'team.write', 'approvals.configure'}
EXTRA_LABELS = {
    'integrations.request': 'Запрашивать подключение потоков данных',
    'ads_search.minus.write': 'Готовить и подтверждать минус-фразы WB',
    'attention.write': 'Изменение порогов внимания',
    'launch_budget.amounts.read': 'Суммы сметы запуска в «Почему так»',
    'approvals.read': 'Просматривать согласования', 'approvals.create': 'Создавать согласования',
    'approvals.decide': 'Принимать решения по согласованиям', 'approvals.configure': 'Настраивать согласования',
    'tasks.approve': 'Подтверждать выполнение задач', 'notifications.read': 'Получать уведомления',
    'system_health.read': 'Просматривать состояние платформы',
    'mp_actions.read': 'Просматривать действия в кабинетах', 'mp_actions.write': 'Готовить и подтверждать действия в кабинетах',
    'marketplace_reports.sync': 'Запускать загрузку отчётов площадок', 'reports.read': 'Просматривать отчёты',
    'reports.write': 'Изменять отчёты', 'tables.read': 'Просматривать ИИ-таблицы', 'tables.write': 'Изменять ИИ-таблицы',
    'quality.read': 'Просматривать качество данных', 'autopilot.read': 'Просматривать автопилот',
    'development.read': 'Просматривать разработку новинок', 'procurement.order.write': 'Изменять заказы поставщикам',
    'committee.read': 'Просматривать ассортиментный комитет', 'committee.vote': 'Голосовать в ассортиментном комитете',
    'committee.finalize': 'Завершать голосование комитета', 'committee.manage': 'Настраивать ассортиментный комитет',
    'committee.filter': 'Допускать идеи к комитету', 'committee.market_review': 'Давать заключение аналитика для комитета',
    'committee.finance_review': 'Давать заключение финансов для комитета',
    'supplier_research.read': 'Просматривать поиск поставщиков',
    'supplier_research.manage': 'Вести запросы и подтверждать КП поставщиков',
    'supplier_research.finance': 'Просматривать КП и подтверждать расчёт поставщиков',
}


def forbidden(code):
    return 'payroll' in code or code == 'audit.write' or code.startswith('system.')


class StrictInput(BaseModel):
    model_config = ConfigDict(extra='forbid')


class NewRole(StrictInput):
    label: StrictStr = Field(min_length=2, max_length=120)
    base_role: StrictStr

    @field_validator('label')
    @classmethod
    def clean_label(cls, value):
        if value != value.strip() or any(ord(c) < 32 for c in value):
            raise ValueError('Укажите название без управляющих символов и пробелов по краям')
        return value

    @field_validator('base_role')
    @classmethod
    def known_base(cls, value):
        if value not in ROLES: raise ValueError('Неизвестная базовая роль')
        return value


class Revision(StrictInput):
    version: StrictInt = Field(ge=0, le=2147483646)


class Change(Revision):
    grants: list[StrictStr] = Field(default_factory=list, max_length=100)
    denies: list[StrictStr] = Field(default_factory=list, max_length=100)
    label: StrictStr | None = Field(default=None, min_length=2, max_length=120)
    preview_hash: StrictStr | None = Field(default=None, max_length=64)

    @field_validator('grants', 'denies')
    @classmethod
    def codes(cls, values):
        if len(set(values)) != len(values) or any(code not in pure.CODES or forbidden(code) for code in values):
            raise ValueError('Выберите известные права; зарплаты и служебные права ролью не выдаются')
        return sorted(values)

    @field_validator('label')
    @classmethod
    def label_valid(cls, value):
        return NewRole.clean_label(value) if value is not None else value


class Reset(Revision):
    preview_hash: StrictStr | None = Field(default=None, max_length=64)


def snapshot(row):
    return {key: getattr(row, key) for key in ('code', 'label', 'base_role', 'grants', 'denies', 'archived', 'version')}


def stored(db, tenant):
    return {row.code: snapshot(row) for row in db.scalars(select(RolePolicy).where(RolePolicy.tenant_id == tenant).execution_options(populate_existing=True))}


def runtime_policies(db, user):
    # Demo and explicitly declared service profiles keep their built-in rights.
    if user.get('demo') or str(user.get('id', '')).startswith(('demo:', 'system:', 'worker:', 'projection:')):
        return {}, 0
    policies = stored(db, user['tenant_id'])
    for code, row in policies.items():
        if row['base_role'] not in ROLES or code in ROLES and (row['base_role'] != code or row['archived']):
            raise HTTPException(409, 'Политика роли повреждена')
    return policies, sum(row['version'] for row in policies.values())


def role_seed(code, policies):
    row = policies.get(code)
    if row is None and code not in ROLES: raise HTTPException(404, 'Роль не найдена в организации')
    return row or {'code': code, 'label': ROLES[code], 'base_role': code, 'grants': [], 'denies': [], 'archived': False, 'version': 0}


def role_rights(row):
    return (set(PERMISSIONS[row['base_role']]) | set(row['grants'])) - set(row['denies'])


def view_access(user):
    if not effective_roles(user) & {'head', 'admin'} or 'team.read' not in permissions(user):
        raise HTTPException(403, 'Роли доступны руководителю и администратору')


def may_write(user):
    return not user.get('demo') and not user['id'].startswith('demo:') and 'admin' in effective_roles(user) and 'team.write' in permissions(user)


def writer(db, user):
    # Serialize with membership changes as well as absent role creation.
    lock_team(db, user['tenant_id'])
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(update(RolePolicy).where(False).values(version=RolePolicy.version))
    from .access_policy_runtime import resolve
    from .access_scope_guard import bind_effective_actor
    verified = enabled_actor(db, user)
    fresh = bind_effective_actor(verified, resolve(db, verified))
    if not may_write(fresh): raise HTTPException(403, 'Редактировать роли может только администратор с правом управления командой')
    return fresh


def roster(db, tenant):
    accounts = {'local:' + row.id: row for row in db.scalars(select(LocalAccount).where(LocalAccount.tenant_id == tenant))}
    result = {}
    for person in db.scalars(select(Employee).where(Employee.tenant_id == tenant).order_by(Employee.name, Employee.id)):
        account = accounts.get(person.subject)
        result[person.subject or 'employee:' + person.id] = {
            'id': person.id, 'subject': person.subject, 'name': person.name,
            'roles': list(account.roles if account else person.roles),
            'active': person.active and (account.active and bool(account.password_hash) if account else True),
            'version': [person.version, account.version if account else 0], 'verified': account is not None,
        }
    for subject, account in accounts.items():
        if subject not in result:
            result[subject] = {'id': account.id, 'subject': subject, 'name': account.login, 'roles': list(account.roles),
                               'active': account.active and bool(account.password_hash), 'version': [0, account.version], 'verified': True}
    # OIDC roles remain verified provider/session claims, never Employee authority.
    for session in db.scalars(select(OIDCSession).where(OIDCSession.tenant_id == tenant, OIDCSession.expires_at > now()).order_by(OIDCSession.expires_at)):
        if not session.subject.startswith('local:'):
            if session.subject in result:
                result[session.subject]['roles'] = list(session.roles)
                result[session.subject]['verified'] = True
            else: result[session.subject] = {'id': session.subject, 'subject': session.subject, 'name': 'Участник организации',
                                            'roles': list(session.roles), 'active': True, 'version': [0, 0], 'verified': True}
    return sorted(result.values(), key=lambda person: (person['id'], person['subject'] or ''))


def verified_roster(db, user):
    people = roster(db, user['tenant_id'])
    current = next((p for p in people if p['subject'] == user['id']), None)
    if current is None:
        people.append({'id': user['id'], 'subject': user['id'], 'name': 'Текущий администратор', 'roles': user['roles'],
                       'active': True, 'version': [0, 0], 'verified': True})
    elif not user['id'].startswith('local:'):
        # A bearer actor need not have an OIDCSession row. Its verified claims
        # count even when Employee alone is deliberately not an authority.
        current.update(roles=list(user['roles']), verified=True)
    return people


def catalog(db, user):
    view_access(user)
    from ..domains.workspace_v2 import ACCESS_AREAS
    policies = stored(db, user['tenant_id']) if not user.get('demo') else {}
    people = roster(db, user['tenant_id'])
    area_codes = {key + '.' + kind for key, _ in ACCESS_AREAS for kind in ('read', 'write')}
    extras = sorted(pure.CODES - area_codes)
    # Every displayed permission has a deliberate human-readable label.
    if set(extras) - EXTRA_LABELS.keys(): raise RuntimeError('Missing role permission label')
    return {'roles': [detail(db, user, code, policies, people) for code in [*ROLES, *sorted(set(policies) - ROLES.keys())]],
            'areas': [{'key': key, 'label': label, 'read': key+'.read' if key+'.read' in pure.CODES else None,
                       'write': key+'.write' if key+'.write' in pure.CODES else None} for key, label in ACCESS_AREAS],
            'extra_permissions': [{'code': code, 'label': EXTRA_LABELS[code]} for code in extras if not forbidden(code)],
            'can_write': may_write(user), 'organization_version': sum(r['version'] for r in policies.values())}


def detail(db, user, code, policies=None, people=None):
    view_access(user)
    policies = stored(db, user['tenant_id']) if policies is None else policies
    row = role_seed(code, policies)
    people = roster(db, user['tenant_id']) if people is None else people
    assigned = [{'id': p['id'], 'name': p['name'], 'active': p['active']} for p in people if code in p['roles']]
    rights = role_rights(row)
    return {**row, 'builtin': code in ROLES, 'base_label': ROLES[row['base_role']],
            'base_permissions': sorted(PERMISSIONS[row['base_role']]), 'permissions': sorted(rights),
            'changed': rights != set(PERMISSIONS[row['base_role']]), 'people': assigned, 'people_count': len(assigned)}


def validate_assignment(db, tenant, roles):
    if len(set(roles)) != len(roles): raise HTTPException(422, 'Укажите уникальные роли')
    policies = stored(db, tenant)
    for code in roles:
        if code not in ROLES and (code not in policies or policies[code]['archived']):
            raise HTTPException(422, 'Неизвестная или архивная роль организации')


def bases_for_codes(db, tenant, roles):
    if all(code in ROLES for code in roles): return set(roles)
    policies = stored(db, tenant)
    return {policies[r]['base_role'] if r in policies and not policies[r]['archived'] else r for r in roles}


def proposed(db, user, code, body, reset=False):
    policies = stored(db, user['tenant_id']);before = role_seed(code, policies)
    if before['version'] != body.version: raise HTTPException(409, CONFLICT)
    if before['archived']: raise HTTPException(409, 'Сначала восстановите роль из архива')
    if reset and code not in ROLES: raise HTTPException(422, 'Сброс к стандарту доступен встроенным ролям')
    after = {**before, 'grants': [] if reset else body.grants, 'denies': [] if reset else body.denies,
             'label': ROLES[code] if reset else body.label or before['label']}
    if code in ROLES and after['label'] != ROLES[code]: raise HTTPException(422, 'Встроенную роль нельзя переименовать')
    if after['base_role'] == 'admin' and 'team.write' not in role_rights(after):
        raise HTTPException(409, 'Нельзя убрать у администратора право редактировать роли (Команда: запись)')
    return policies, before, after


def person_context(db, tenant, person, policies):
    from .access_policy_runtime import owned
    subject = person['subject'] or 'employee:' + person['id']
    actor = {'id': subject, 'tenant_id': tenant, 'roles': person['roles']}
    personal = owned(db, actor, pure.subject_hash(subject)) if person['subject'] else None
    return pure.calculate(actor, personal.configuration if personal else None, personal.version if personal else 0,
                          policies, sum(row['version'] for row in policies.values()))


def preview(db, user, code, body, reset=False):
    view_access(user)
    policies, before, after = proposed(db, user, code, body, reset)
    next_policies = {**policies, code: after}
    from .platform import SECTION_PERMISSIONS
    changes = [];basis = [];admins_after = 0;admins_before = 0
    people = verified_roster(db, user)
    for person in people:
        current = person_context(db, user['tenant_id'], person, policies)
        future = person_context(db, user['tenant_id'], person, next_policies)
        is_admin = 'admin' in dict(current.role_bases).values()
        if person['active'] and person['verified'] and is_admin and PROTECTED <= current.permissions: admins_before += 1
        if person['active'] and person['verified'] and is_admin and PROTECTED <= future.permissions: admins_after += 1
        basis.append([person, current.policy_hash, future.policy_hash])
        if code not in person['roles']: continue
        added = future.permissions - current.permissions;removed = current.permissions - future.permissions
        changes.append({'id': person['id'], 'name': person['name'], 'active': person['active'], 'added': sorted(added), 'removed': sorted(removed),
                        'opened_sections': [section for section, right in SECTION_PERMISSIONS.items() if right in added],
                        'closed_sections': [section for section, right in SECTION_PERMISSIONS.items() if right in removed]})
    if admins_before and not admins_after:
        raise HTTPException(409, 'Последний активный администратор должен сохранить управление командой и настройку согласований')
    value = {'tenant': user['tenant_id'], 'actor': user['id'], 'code': code, 'before': before, 'after': after,
             'people': basis, 'organization_version': sum(r['version'] for r in policies.values())}
    return {'preview_hash': pure.digest(value), 'people': changes,
            'added': sorted(role_rights(after) - role_rights(before)), 'removed': sorted(role_rights(before) - role_rights(after))}


def audit_change(db, user, before, after, operation):
    log(db, user, 'role.policy_changed', {'code': after['code'], 'label': after['label'], 'operation': operation,
        'before': before, 'after': after,
        'added': sorted(role_rights(after) - (role_rights(before) if before else set())),
        'removed': sorted((role_rights(before) if before else set()) - role_rights(after))})


def save(db, user, code, body, reset=False):
    user = writer(db, user)
    check = preview(db, user, code, body, reset)
    if not body.preview_hash or body.preview_hash != check['preview_hash']:
        raise HTTPException(409, 'Повторите предпросмотр изменений: состав людей или настройки изменились')
    _, before, after = proposed(db, user, code, body, reset)
    if before['version'] or role_rights(before) != role_rights(after):
        persist(db, user, before, after, 'reset' if reset else 'updated')
    return detail(db, user, code)


def persist(db, user, before, after, operation):
    values = {key: after[key] for key in ('label', 'base_role', 'grants', 'denies', 'archived')}
    values.update(version=(before['version'] if before else 0)+1, updated_by=user['id'], updated_at=now())
    if before and before['version']:
        result = db.execute(update(RolePolicy).where(RolePolicy.tenant_id == user['tenant_id'], RolePolicy.code == after['code'],
                            RolePolicy.version == before['version']).values(**values), execution_options={'synchronize_session': False})
        if result.rowcount != 1: raise HTTPException(409, CONFLICT)
    else:
        db.add(RolePolicy(tenant_id=user['tenant_id'], code=after['code'], **values))
    after = {**after, 'version': values['version']}
    audit_change(db, user, before, after, operation)
    db.flush()


def create(db, user, body):
    user = writer(db, user);policies = stored(db, user['tenant_id'])
    if sum(code not in ROLES for code in policies) >= 20: raise HTTPException(409, 'В организации может быть не больше 20 собственных ролей, включая архив')
    slug = re.sub('[^a-z0-9]+', '_', body.label.lower()).strip('_')[:40] or 'role'
    code = 'custom_' + slug + '_' + uuid4().hex[:8]
    after = {'code': code, 'label': body.label, 'base_role': body.base_role, 'grants': [], 'denies': [], 'archived': False, 'version': 0}
    persist(db, user, None, after, 'created')
    return detail(db, user, code)


def archive(db, user, code, body, restore=False):
    user = writer(db, user)
    before = role_seed(code, stored(db, user['tenant_id']))
    if code in ROLES: raise HTTPException(422, 'Встроенную роль нельзя архивировать')
    if before['version'] != body.version: raise HTTPException(409, CONFLICT)
    if before['archived'] == (not restore): raise HTTPException(409, 'Роль уже находится в этом состоянии')
    people = [p['name'] for p in roster(db, user['tenant_id']) if code in p['roles']]
    if people and not restore: raise HTTPException(409, 'Сначала смените роль у людей: ' + ', '.join(people))
    after = {**before, 'archived': not restore}
    persist(db, user, before, after, 'restored' if restore else 'archived')
    return detail(db, user, code)


def history(db, user, limit=100):
    view_access(user)
    names = {p['subject']: p['name'] for p in roster(db, user['tenant_id']) if p['subject']}
    return {'items': [{'id': row.id, 'actor': row.actor, 'actor_name': names.get(row.actor, 'Участник организации'), 'at': row.created_at, **row.detail}
        for row in db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'], Audit.action == 'role.policy_changed')
                              .order_by(Audit.created_at.desc(), Audit.id).limit(limit))]}


def protect_membership(db, user, subject, roles, active):
    """Keep the last usable administrator through every identity editor."""
    people = verified_roster(db, user)
    policies = stored(db, user['tenant_id'])
    before_count = after_count = 0
    for person in people:
        if person['active'] and person['verified']:
            context = person_context(db, user['tenant_id'], person, policies)
            if 'admin' in dict(context.role_bases).values() and PROTECTED <= context.permissions:
                before_count += 1
        candidate = {**person, 'roles': list(roles), 'active': active} if person['subject'] == subject else person
        if candidate['active'] and candidate['verified']:
            context = person_context(db, user['tenant_id'], candidate, policies)
            if 'admin' in dict(context.role_bases).values() and PROTECTED <= context.permissions:
                after_count += 1
    if before_count and not after_count:
        raise HTTPException(409, 'Нельзя оставить организацию без активного администратора с управлением командой и согласованиями')


def protect_personal_change(db, user, subject_hash, configuration):
    """Personal revocations share the tenant lock with membership/role writes."""
    if not configuration.blocked and not PROTECTED.intersection(configuration.denies): return
    policies = stored(db, user['tenant_id'])
    count_before = count_after = 0
    for person in verified_roster(db, user):
        if not person['active'] or not person['verified']: continue
        current = person_context(db, user['tenant_id'], person, policies)
        if 'admin' not in dict(current.role_bases).values(): continue
        future = current
        if current.subject_hash == subject_hash:
            future = pure.calculate({'id': person['subject'], 'tenant_id': user['tenant_id'], 'roles': person['roles']},
                configuration, 1, policies, sum(r['version'] for r in policies.values()))
        count_before += PROTECTED <= current.permissions
        count_after += PROTECTED <= future.permissions
    if count_before and not count_after:
        raise HTTPException(409, 'Последний активный администратор должен сохранить управление командой и настройку согласований')


EXTRA_LABELS['price_floors.write'] = 'Настраивать минимальные цены по площадкам'
EXTRA_LABELS['ads_bid.write'] = 'Настраивать биддер и подтверждать ставки и паузы WB'
EXTRA_LABELS['calc_settings.write'] = 'Изменять параметры расчётов организации'
EXTRA_LABELS['price_economics.read'] = 'Смотреть ставки для расчёта маржи SKU'
EXTRA_LABELS['price_economics.write'] = 'Фиксировать ставки для расчёта маржи SKU'
EXTRA_LABELS['site.read'] = 'Смотреть настройки сайта, интернет-магазина и ключи API'
EXTRA_LABELS['site.write'] = 'Управлять публикацией товаров, интернет-магазином и ключами API'
