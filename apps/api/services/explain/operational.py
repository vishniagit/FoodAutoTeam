"""Count workflows using the same tenant-scoped records as their screens."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from itertools import islice
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select

from ...models import now
from ...security import effective_roles, permissions
from .. import dd2_attention as marks, platform_core as core, sla
from .common import PROVIDERS, bad, gap, link, response, take_path, term
from .contracts import ExplainBreakdown, ExplainContributor, ExplainRow, ExplainRows, LinkNote


@dataclass
class Record:
    dimensions: tuple
    key: str
    label: str
    href: str
    signal: object = None
    day: date | None = None


class Filters(BaseModel):
    model_config = ConfigDict(extra='forbid')


def parse(body, schema):
    try:
        return schema.model_validate(body.filters)
    except ValidationError:
        bad('Некорректные фильтры расшифровки')


def count(body, records, levels, label, source, href, freshness=()):
    if body.metric != 'count':
        bad()
    breadcrumbs = []
    path = take_path(body.path, tuple(key for key, _ in levels))
    for index, key in enumerate(path):
        records = [r for r in records if r.dimensions[index][0] == key]
        if not records:
            raise HTTPException(404, 'Записи выбранной группы не найдены')
        breadcrumbs.append(records[0].dimensions[index][1])
    signals = {}
    for record in records:
        if record.signal:
            code = record.signal.rule
            signals[code] = marks.strongest((signals.get(code), record.signal))
    breakdown = rows = None
    if path and len(path) == len(levels) or not levels:
        rows = ExplainRows(total=len(records), href=href, items=[
            ExplainRow(key=r.key, label=r.label, value=1, day=r.day, source=source, href=r.href)
            for r in records[:50]])
    elif records:
        index = len(path)
        dimension, title = levels[index]
        groups = defaultdict(list)
        for record in records:
            groups[record.dimensions[index]].append(record)
        breakdown = ExplainBreakdown(dimension=dimension, label=title, reconciled=True, items=[
            ExplainContributor(key=key, label=name, value=len(items),
                               share=100 * len(items) / len(records),
                               attention=marks.strongest(r.signal for r in items))
            for (key, name), items in sorted(groups.items(), key=lambda group: (-len(group[1]), group[0][1]))])
    return response(body, label, 'шт.', len(records), breadcrumbs=breadcrumbs,
                    formula=[term('Количество записей', len(records), unit='шт.')], breakdown=breakdown,
                    rows=rows, attention=list(signals.values()), freshness=list(freshness) or [LinkNote(text=source, href=href)],
                    gaps=[] if records else [gap('По выбранным условиям записей нет', href)])


ACTION_KINDS = {'price': 'Цена', 'promo_join': 'Участие в акции', 'promo_leave': 'Выход из акции',
                'review_reply': 'Ответ на отзыв', 'question_answer': 'Ответ на вопрос', 'card_create': 'Создание карточки',
                'card_update': 'Изменение карточки', 'card_media': 'Медиа карточки'}


def source_notes(db, user, kind, href, provider=None):
    from ..attention_freshness import sources

    return [LinkNote(text='Данные устарели · ' + PROVIDERS.get(row.provider, 'Источник'),
                     href=href) for row in sources(db, user) if row.source == kind and
            (not provider or row.provider == provider)]


def provider_group(provider):
    return provider, PROVIDERS.get(provider, provider or 'Площадка не указана')


def pages(fetch, *, limit=100):
    cursor = None
    while True:
        page = fetch(cursor=cursor, limit=limit)
        yield from page['items']
        cursor = page['next_cursor']
        if cursor is None:
            break


from ..customization import ValueFilter


class TaskFilters(Filters):
    scope: Literal['mine', 'team'] = 'team'
    role: str = Field('', max_length=40)
    source: str = Field('', max_length=60)
    status: Literal['active', 'all', 'open', 'in_progress', 'waiting', 'done', 'cancelled'] = 'active'
    q: str = Field('', max_length=120)
    due_from: date | None = None
    due_until: date | None = None
    assignee_id: str = Field('', max_length=100)
    overdue: bool = False
    preset: Literal['inbox', 'today', 'upcoming', 'undated', 'all', 'team'] = 'all'
    view: Literal['all', 'mine', 'approvals_mine', 'approvals_sent'] = 'all'
    type_code: str = Field('', max_length=40)
    custom_filters: list[ValueFilter] = Field(default_factory=list, max_length=50)
    only_attention: bool = False
    unassigned: bool = False
    team: Literal['people', 'workload', 'processes', 'done_7d'] | None = None


def tasks(db, user, body, settings):
    from ...models import Task
    from ...task_transition_models import TaskTransitionFact
    from ...workspace_models import Employee
    from ...workspace_v2_models import WorkspaceProcessRun
    from ..calculation_center import whole_workspace
    from ..platform_tasks import listing_query

    filters = parse(body, TaskFilters)
    options = filters.model_dump(exclude={'custom_filters', 'only_attention'})
    team = options.pop('team')
    unassigned = options.pop('unassigned')
    employees = {r.id: r for r in db.scalars(select(Employee).where(Employee.tenant_id == user['tenant_id']))}
    if team:
        core.authorize(user, 'team.read')
        whole_workspace(user)
        employee = options['assignee_id']
        if employee and employee not in employees:
            raise HTTPException(404, 'Сотрудник не найден')
        if team == 'workload' and not effective_roles(user) & {'head', 'admin'}:
            if employee and employees[employee].subject != user['id']:
                raise HTTPException(404, 'Сотрудник не найден')
            own_ids = [r.id for r in employees.values() if r.subject == user['id']]
        else:
            own_ids = None
    query = listing_query(db, user, **options, custom_filters=filters.custom_filters)
    if unassigned:
        query = query.where(Task.assignee_id.is_(None))
    if team == 'workload' and own_ids is not None:
        query = query.where(Task.assignee_id.in_(own_ids))
    if team == 'done_7d':
        at = now()
        query = query.where(Task.id.in_(select(TaskTransitionFact.task_id).where(
            TaskTransitionFact.tenant_id == user['tenant_id'], TaskTransitionFact.to_status == 'done',
            TaskTransitionFact.event_at >= at - timedelta(days=7), TaskTransitionFact.event_at <= at)))
    rows = db.scalars(query.order_by(Task.due_at, Task.id)).all()
    processes = {}
    if any(r.source == 'process' for r in rows):
        for run in db.scalars(select(WorkspaceProcessRun).where(WorkspaceProcessRun.tenant_id == user['tenant_id'])):
            for step in run.steps:
                processes[step.get('task_id')] = (run.process_id, run.title)
    marker = marks.task_marker(db, user, settings) if rows else None
    records = []
    for row in rows:
        signal = marker({'status': row.status, 'due_at': row.due_at})
        if filters.only_attention and signal is None:
            continue
        person = employees.get(row.assignee_id)
        process = processes.get(row.id, (None, 'Вне процесса'))
        records.append(Record(((row.assignee_id, person.name if person else 'Без исполнителя'),
                               process), row.id, row.title,
                              link('/tasks/' + row.id),
                              signal,
                              sla.utc(row.due_at).date() if row.due_at else None))
    return count(body, records, (('employee', 'Сотрудники'), ('process', 'Процессы')),
                 'Задачи', 'Журнал задач', '/tasks')


class EditorFilters(Filters):
    view: Literal['editor']
    q: str = Field('', max_length=120)
    cursor: str | None = Field(None, max_length=2048)
    limit: int = Field(8, ge=1, le=100)
    publication_status: Literal['draft', 'exported', 'published', 'revoked'] | None = None


def editor_projects(db, user, body):
    from ..platform_editor import projects

    options = parse(body, EditorFilters)
    result = projects(db, user, q=options.q, cursor=options.cursor, limit=options.limit)
    names = {'draft': 'Черновик', 'exported': 'Экспортирован', 'published': 'Опубликован', 'revoked': 'Публикация отозвана'}
    href = link('/editor', mode='layout', view='projects', q=options.q, cursor=options.cursor)
    records = [
        Record(((r['sku_id'], r['sku_name']), (r['publication_status'], names[r['publication_status']])),
               r['id'], r['title'], link('/editor', mode='layout', sku=r['sku_id'], project=r['id']),
               day=date.fromisoformat(r['updated_at'][:10]))
        for r in result['items']
        if not options.publication_status or options.publication_status == r['publication_status']
    ]
    return count(body, records, (('sku', 'Товары'), ('stage', 'Этапы публикации')),
                 'Проекты редактора', 'Реестр проектов', href)


class ContentFilters(Filters):
    provider: Literal['wb', 'ozon', 'ym'] | None = None
    stage: Literal['photos', 'content', 'validation', 'confirmation', 'status'] | None = None
    assignee: str | None = Field(None, max_length=100)
    has_issues: bool | None = None
    q: str = Field('', max_length=120)
    source: Literal['attention', 'design'] | None = None
    only_attention: bool = False


def content(db, user, body, settings):
    if body.filters.get('view') == 'editor':
        return editor_projects(db, user, body)
    from ..platform_factory import queue
    options = parse(body, ContentFilters).model_dump()
    stage_names = {'photos': 'Фото', 'content': 'Материалы', 'validation': 'Проверка',
                   'confirmation': 'Подтверждение', 'status': 'Публикация'}
    href = link('/factory', tab='queue', **{**options, 'only_attention': 'true' if options['only_attention'] else None})
    records = [Record((provider_group(r['provider']), (r['stage'], stage_names[r['stage']])),
                      r['id'], r['title'], link('/factory', tab='wizard', sku=r['sku_id']) if r['sku_id'] else href,
                      r['attention'])
               for r in queue(db, user, **options, limit=None)['items']]
    return count(body, records, (('provider', 'Площадки'), ('stage', 'Этапы')), 'Карточки в очереди', 'Фабрика карточек', href,
                 source_notes(db, user, 'content', href, options['provider']))


class FeedbackFilters(Filters):
    provider: Literal['wb', 'ozon', 'ym'] | None = None
    kind: Literal['review', 'question'] | None = None
    rating: int | None = Field(None, ge=1, le=5)
    product: str | None = Field(None, max_length=128)
    record_id: str | None = Field(None, max_length=150)
    since: date | None = None
    until: date | None = None
    unanswered: bool | None = None
    overdue: bool | None = None
    period_filtered: bool = False
    history_days: int | None = Field(None, ge=1, le=365)
    open_only: bool = False


def feedback(db, user, body, settings):
    from ..platform_feedback import get, listing, OPEN
    options = parse(body, FeedbackFilters).model_dump()
    record_id = options.pop('record_id')
    days = options.pop('history_days')
    open_only = options.pop('open_only')
    if days and not options['since']:
        options['since'] = now().date() - timedelta(days=days - 1)
    if options.pop('period_filtered'):
        options.update(since=body.period.since, until=body.period.until)
    labels = {'new': 'Новые', 'waiting': 'Ожидают', 'draft': 'Черновики', 'escalated': 'Переданы на разбор',
              'answered': 'С ответом', 'published': 'Опубликованы', 'failed': 'Ошибка'}
    instant = now()
    items = [get(db, user, record_id)] if record_id else pages(lambda **p: listing(db, user, **options, **p))
    if days:
        items = islice(items, 10_000)
    records = [Record((provider_group(r['provider']), (r['status'], labels.get(r['status'], 'Другой статус'))),
                      r['id'], r['name'], link('/feedback', selected=r['id'], provider=r['provider']),
                      marks.feedback(settings, r, instant), r['created_at'].date())
               for r in items if not open_only or not r['answered'] and r['status'] in OPEN]
    href = link('/feedback', **options)
    return count(body, records, (('provider', 'Площадки'), ('status', 'Статусы')),
                 'Отзывы и вопросы', 'Журнал обращений', href,
                 source_notes(db, user, 'feedback', href, options['provider']))


class WorkFilters(Filters):
    view: Literal['decisions', 'signals', 'automations']
    record_id: str | None = Field(None, max_length=150)
    provider: Literal['wb', 'ozon', 'ym'] | None = None
    kind: str | None = Field(None, max_length=40)
    rule_id: str | None = Field(None, max_length=100)
    status: str | None = Field(None, max_length=40)


def work_queue(db, user, body, settings):
    if body.filters.get('view') == 'insight_signal':
        from . import insight_signals
        return insight_signals.explain(db, user, body, settings)
    from .. import automations, platform_autopilot
    options = parse(body, WorkFilters).model_dump()
    view = options.pop('view')
    record_id = options.pop('record_id')
    records = []
    if view == 'decisions':
        href = link('/autopilot', tab='journal', **options)
        for r in pages(lambda **p: platform_autopilot.decisions(db, user, **options, **p, decorate=False, identity=record_id)):
            rule = (r['payload'].get('autopilot') or {}).get('rule_id') or r['kind']
            records.append(Record(((rule, ACTION_KINDS.get(r['kind'], 'Действие площадки')), provider_group(r['provider'])), r['id'],
                                  r['subject'], link('/autopilot', tab='journal'),
                                  marks.error(settings, r['status']), r['created_at'].date()))
        label, source = 'Решения автопилота', 'Журнал действий'
    elif view == 'signals':
        href = '/autopilot?tab=queue'
        for r in pages(lambda **p: platform_autopilot.signals(db, user, **p)):
            if record_id and record_id != r['id']:
                continue
            records.append(Record(((r['source'], r['source']), provider_group(r.get('provider'))),
                                  r['id'], r['title'], link('/tasks/' + r['id']),
                                  r.get('attention'), r['created_at'].date()))
        label, source = 'Задачи по сигналам', 'Журнал задач'
    else:
        href = '/autopilot?tab=automations'
        data = automations.listing(db, user)
        for rule in data['items']:
            if options['rule_id'] and rule['id'] != options['rule_id']:
                continue
            for r in automations.runs(db, user, rule['id'], limit=None)['items']:
                if options['status'] and r['status'] != options['status']:
                    continue
                records.append(Record(((rule['id'], rule['name']), provider_group(None)),
                                      r['event_key'], r['event_key'], href, marks.error(settings, r['status']), r['at'].date()))
        if options['rule_id'] and not any(r['id'] == options['rule_id'] for r in data['items']):
            raise HTTPException(404, 'Автоматизация не найдена')
        label, source = 'Запуски автоматизаций', 'Журнал автоматизаций'
    if record_id and not records:
        raise HTTPException(404, 'Запись не найдена')
    result = count(body, records, (('rule', 'Правила'), ('provider', 'Площадки')), label, source, href)
    if record_id and view == 'decisions' and result.rows:
        journal = platform_autopilot.journal(db, user, record_id)
        item = journal['item']
        result.facts = [term('Подтверждение', int(item['confirmed_at'] is not None), unit='шт.'),
                        term('Сохранённая проверка чтением', int(journal['readback'] is not None), unit='шт.'),
                        term('Записи журнала решения', len(journal['events']), unit='шт.')]
        reason = journal['readback_reason']
        if reason:
            result.gaps.append(gap(reason, href))
    return result


class SyncFilters(Filters):
    view: Literal['streams', 'runs', 'linked_runs'] = 'streams'
    provider: Literal['wb', 'ozon', 'ym'] | None = None
    stream: str | None = Field(None, max_length=100)
    account: str | None = Field(None, max_length=100)
    recent: bool = False
    record_id: str | None = Field(None, max_length=100)


def synchronizations(db, user, body, settings):
    from ...marketplace_work_models import MarketplaceAccount, MarketplaceJob
    from .. import finance_sources, settings_v2
    from ..cash_ledger import can_payroll
    from ..calculation_center import whole_workspace
    options = parse(body, SyncFilters)
    core.authorize(user, 'integrations.read')
    href = '/settings?tab=synchronizations'
    records = []
    freshness = []
    if options.view == 'linked_runs':
        whole_workspace(user)
        core.authorize(user, 'finance.read')
        if not can_payroll(db, user):
            raise HTTPException(403, 'Нет доступа к связанным источникам')
        if not options.stream:
            bad('Укажите связанный источник')
        source = finance_sources.owned(db, user['tenant_id'], options.stream)
        finance_sources.private_access(db, user, source)
        for r in finance_sources.list_runs(db, user, options.stream)['jobs']:
            records.append(Record((('sheets', 'Связанные книги'), (source.id, source.name)),
                                  r['id'], 'Загрузка книги', href, marks.error(settings, r['state']), r['created_at'].date()))
    elif options.view == 'runs':
        query = select(MarketplaceJob, MarketplaceAccount).outerjoin(
            MarketplaceAccount, (MarketplaceJob.account_id == MarketplaceAccount.id) &
            (MarketplaceJob.tenant_id == MarketplaceAccount.tenant_id)).where(MarketplaceJob.tenant_id == user['tenant_id'])
        if options.provider:
            query = query.where(MarketplaceAccount.provider == options.provider)
        if options.stream:
            query = query.where(MarketplaceJob.kind == options.stream)
        if options.account:
            if not db.scalar(select(MarketplaceAccount.id).where(MarketplaceAccount.tenant_id == user['tenant_id'],
                                                                 MarketplaceAccount.id == options.account)):
                raise HTTPException(404, 'Интеграция не найдена')
            query = query.where(MarketplaceAccount.id == options.account)
        if options.record_id:
            query = query.where(MarketplaceJob.id == options.record_id)
        query = query.order_by(MarketplaceJob.created_at.desc(), MarketplaceJob.id)
        if options.recent:
            query = query.limit(50)
        for r, account in db.execute(query):
            title = settings_v2.KINDS.get(r.kind, r.kind)
            records.append(Record((provider_group(account.provider if account else None), (r.kind, title)),
                                  r.id, title, href,
                                  marks.error(settings, r.status), r.created_at.date()))
    else:
        instant = now()
        for r in settings_v2.overview(db, user)['streams']:
            if options.provider and options.provider != r['provider'] or options.stream and options.stream != r['kind']:
                continue
            warning = marks.sync(settings, r, instant)
            if r['last_success_at'] or warning:
                freshness.append(LinkNote(text=f'{r["provider_name"]} · {r["name"]}' + (' · Данные устарели' if warning else ''),
                                          updated_at=r['last_success_at'], href=href))
            records.append(Record((provider_group(r['provider']), (r['kind'], r['name'])), r['kind'], r['name'], href,
                                  warning, r['last_success_at'].date() if r['last_success_at'] else None))
    if options.record_id and not records:
        raise HTTPException(404, 'Запуск не найден')
    return count(body, records, (('integration', 'Интеграции'), ('stream', 'Потоки')),
                 'Потоки синхронизации' if options.view == 'streams' else 'Запуски синхронизации',
                 'Журнал синхронизации', href, freshness)


class RoleFilters(Filters):
    role: str | None = Field(None, max_length=64)


def role_people(db, user, body, settings):
    from .. import role_policies
    options = parse(body, RoleFilters)
    roles = [role_policies.detail(db, user, options.role)] if options.role else role_policies.catalog(db, user)['roles']
    href = '/settings?tab=roles'
    records = [Record(((r['code'], r['label']),), person['id'], person['name'], href)
               for r in roles for person in r['people']]
    return count(body, records, (('role', 'Роли'),), 'Назначения ролей', 'Роли организации', href)
