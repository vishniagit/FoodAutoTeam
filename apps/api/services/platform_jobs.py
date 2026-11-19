"""V25: the background queue in plain words — the one place that names a job and links its result.

Every source the top-bar queue shows is mapped here: AI jobs (by task code), web research and
marketplace syncs (by stream kind). The queue endpoint and the bell notification about a finished
AI job both use these labels and result addresses, so the two never disagree.
"""
from datetime import datetime, timedelta, timezone
import json
import re
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, or_, select

from ..ai_job_models import AIJob
from ..models import SKU, Notification, now
from ..security import permissions

LEASE = timedelta(minutes=10)  # ai_jobs.LEASE: a running job's start is its lease minus this
AI_RECENT = timedelta(hours=24)
SYNC_RECENT = timedelta(hours=2)  # failed loads stay this long; finished ones only SYNC_DONE
SYNC_DONE = timedelta(minutes=30)
SYNC_DONE_LIMIT = 3
NOTICE_KIND = 'ai.job'
MONTHS = ('январь', 'февраль', 'март', 'апрель', 'май', 'июнь', 'июль', 'август', 'сентябрь', 'октябрь', 'ноябрь', 'декабрь')

# task code → (what is being done, what the result is, where it opens). {name}/{count}/{rows}/{month} are filled per job.
AI_TASKS = {
    'day_summary': ('ИИ пишет сводку дня', 'Сводка дня', '/home'),
    'anomaly_explain': ('ИИ объясняет резкие скачки и падения', 'Объяснение резких скачков и падений', '/insights?tab=anomalies'),
    'block_explain': ('ИИ объясняет блок', 'Объяснение блока', None),
    'change_explain': ('ИИ объясняет изменение продаж', 'Объяснение изменения продаж', '/insights'),
    'table_ai_cell': ('ИИ размечает {rows} в таблице «{name}»', 'Разметка {rows} в таблице «{name}»', '/tables/{id}'),
    'report_summary': ('ИИ пишет вывод по отчёту «{name}»', 'Вывод по отчёту «{name}»', '/reports/{id}'),
    'nl_report_query': ('ИИ строит таблицу по вопросу «{name}»', 'Таблица по вопросу «{name}»', '/home'),
    'card_images': ('Генерация изображения для «{name}»', 'Изображение для «{name}»', '/editor?mode=images&sku={id}'),
    'card_content': ('ИИ пишет тексты карточки «{name}»', 'Тексты карточки «{name}»', '/factory?sku={id}&step=2'),
    'card_category': ('ИИ подбирает категорию для «{name}»', 'Категория для «{name}»', '/factory?sku={id}&step=2'),
    'content_draft': ('ИИ пишет черновик карточки «{name}»', 'Черновик карточки «{name}»', '/products/{id}'),
    'price_advice': ('ИИ советует цену для «{name}»', 'Совет по цене для «{name}»', '/products/{id}'),
    'review_reply': ('ИИ пишет ответ на отзыв', 'Черновик ответа на отзыв', '/feedback?selected={id}'),
    'question_answer': ('ИИ пишет ответ на вопрос покупателя', 'Черновик ответа на вопрос', '/feedback?selected={id}'),
    'expense_classify': ('ИИ разносит расходы по статьям за {month}', 'Статьи расходов за {month}', '/finance?tab=expenses&month={id}'),
    'article_suggest': ('ИИ подбирает статьи расходов', 'Подсказка статей расходов', '/finance?tab=expenses'),
    'idea_research': ('ИИ делает вывод по идее «{name}»', 'Вывод по идее «{name}»', '/new-products?kind=idea&selected={id}'),
    'import_mapping': ('ИИ сопоставляет колонки импорта', 'Сопоставление колонок импорта', None),
    'weekly_comment': ('ИИ пишет комментарий к недельному отчёту', 'Комментарий к недельному отчёту', None),
}
UNKNOWN_AI = ('ИИ выполняет задание', 'Задание ИИ', None)

SYNC_KINDS = {
    'orders': ('заказов', '/sales'), 'sales': ('продаж', '/sales'), 'stocks': ('остатков', '/supply?tab=marketplace'),
    'catalog': ('каталога', '/products'), 'finance': ('финансового отчёта', '/finance'), 'payments': ('выплат', '/finance'),
    'reviews': ('отзывов', '/feedback'), 'questions': ('вопросов покупателей', '/feedback'), 'prices': ('цен', '/sales?tab=prices'),
    'promos': ('акций', '/sales?tab=prices'), 'ads': ('рекламы', '/sales?tab=ads'), 'funnel': ('воронки', '/sales?tab=funnel'),
}
PROVIDERS = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Я.Маркета'}


def plural(n, one, few, many):
    n = abs(n) % 100
    if 11 <= n <= 19: return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many


def short(text, limit=60):
    text = ' '.join(str(text or '').split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def human_error(text, *, sync=False):
    """A reason a person can act on; raw technical text never reaches the panel."""
    if not text:
        return 'Причина не сохранена — попробуйте ещё раз'
    low = str(text).lower()
    if '429' in low or 'too many' in low or 'rate limit' in low or 'лимит запросов' in low:
        return 'Площадка ограничила частоту запросов — загрузка повторится сама позже' if sync else 'Слишком много запросов — повторите позже'
    if re.search(r'\b(401|403)\b', low) or 'unauthorized' in low or 'forbidden' in low or 'invalid token' in low:
        return 'Ключ API не подходит или у него нет нужных прав — проверьте Настройки → Интеграции'
    if 'timeout' in low or 'timed out' in low or 'не ответил вовремя' in low:
        return 'Сервис не ответил вовремя — попробуйте ещё раз'
    if re.search(r'\b5\d\d\b', low) or 'unavailable' in low:
        return 'Сервис площадки временно недоступен — повторим позже' if sync else 'Сервис ИИ временно недоступен — попробуйте позже'
    if not re.search('[а-яё]', low):
        return 'Техническая ошибка — попробуйте ещё раз; если повторится, сообщите администратору'
    return short(text, 200)


def notice_id(job_id):
    return str(uuid5(NAMESPACE_URL, 'platform-ai-job:' + job_id))


def aware(value):
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _subject(db, job):
    """{id, name, rows, month} the labels need; missing objects degrade to a generic label."""
    from ..ai_table_models import AICellRun, AITable
    tenant, subject = job.tenant_id, job.subject_id
    code = job.task_code
    if code == 'table_ai_cell':
        table_id, rows = db.execute(select(AICellRun.table_id, func.count()).where(AICellRun.tenant_id == tenant,
            AICellRun.batch_id == subject).group_by(AICellRun.table_id).limit(1)).first() or (None, 0)
        table = db.get(AITable, table_id) if table_id else None
        return {'id': table_id, 'name': table.name if table and table.tenant_id == tenant else 'таблица',
                'rows': f"{rows} {plural(rows, 'строку', 'строки', 'строк')}" if rows else 'строки'}
    if code == 'report_summary':
        from ..report_models import SavedReport
        identity = subject.rpartition(':')[0] or subject
        row = db.get(SavedReport, identity)
        return {'id': identity, 'name': short(row.name) if row and row.tenant_id == tenant else 'отчёт'}
    if code == 'nl_report_query':
        from ..report_models import ReportQuestion
        row = db.get(ReportQuestion, subject)
        return {'id': subject, 'name': short(row.text) if row and row.tenant_id == tenant else 'вопрос к данным'}
    if code == 'card_images':
        from ..design_revision_models import DesignProjectRevision
        from ..workspace_models import DesignProject
        revision = db.get(DesignProjectRevision, subject)
        project = db.get(DesignProject, revision.project_id) if revision and revision.tenant_id == tenant else None
        sku = db.get(SKU, project.sku_id) if project and project.tenant_id == tenant else None
        return {'id': project.sku_id if project else '', 'name': short(sku.name) if sku else (short(project.title) if project else 'карточка')}
    if code in ('card_content', 'card_category'):
        try:
            sku_id = json.loads(subject)[0]
        except (ValueError, TypeError, IndexError, KeyError):
            sku_id = ''
        sku = db.get(SKU, sku_id) if sku_id else None
        return {'id': sku_id, 'name': short(sku.name) if sku and sku.tenant_id == tenant else 'товар'}
    if code in ('content_draft', 'price_advice'):
        sku = db.get(SKU, subject)
        return {'id': subject, 'name': short(sku.name) if sku and sku.tenant_id == tenant else 'товар'}
    if code == 'idea_research':
        from ..workspace_models import Idea
        identity = subject.rpartition(':')[0] or subject
        idea = db.get(Idea, identity)
        return {'id': identity, 'name': short(idea.title) if idea and idea.tenant_id == tenant else 'идея'}
    if code == 'expense_classify':
        match = re.fullmatch(r'(\d{4})-(\d{2})', subject or '')
        month = f'{MONTHS[int(match[2]) - 1]} {match[1]}' if match and 1 <= int(match[2]) <= 12 else 'месяц'
        return {'id': subject, 'month': month}
    return {'id': subject}


def describe_ai(db, job):
    """(label, result title, href) of an AI job."""
    doing, what, href = AI_TASKS.get(job.task_code, UNKNOWN_AI)
    values = {'name': '', 'rows': '', 'month': '', **_subject(db, job)}
    if href and '{id}' in href and not values.get('id'):
        href = href.split('?')[0].replace('/{id}', '')  # a lost subject still opens its section
    values['id'] = quote(str(values.get('id') or ''), safe='')
    try:
        return doing.format(**values), what.format(**values), href.format(**values) if href else None
    except (KeyError, IndexError):
        return UNKNOWN_AI


def _ai_item(db, job):
    label, title, href = describe_ai(db, job)
    status = job.status if job.status in ('queued', 'running', 'done', 'failed') else 'queued'
    started = None
    if status == 'running':
        started = aware(job.lease_until) - LEASE if job.lease_until else aware(job.updated_at)
    return {'id': job.id, 'source': 'ai', 'code': job.task_code, 'label': label, 'result_title': title, 'status': status,
            'created_at': aware(job.created_at), 'started_at': started, 'finished_at': aware(job.finished_at),
            'error': human_error(job.error) if status == 'failed' else None,
            'href': href if status == 'done' else None, 'page': href,
            'notice_id': notice_id(job.id) if status in ('done', 'failed') else None}


def _research(db, user, since):
    from ..discovery_models import DiscoverySearch
    from .discovery import ERRORS
    rows = db.scalars(select(DiscoverySearch).where(DiscoverySearch.tenant_id == user['tenant_id'], DiscoverySearch.creator == user['id'],
        or_(DiscoverySearch.status.in_(('queued', 'running')), DiscoverySearch.created_at >= since))
        .order_by(DiscoverySearch.created_at.desc()).limit(10))
    items = []
    for row in rows:
        status = {'completed': 'done', 'partial': 'done', 'queued': 'queued', 'running': 'running'}.get(row.status, 'failed')
        query = short((row.brief or {}).get('query') or 'новые товары')
        href = '/new-products?tab=research'
        items.append({'id': row.id, 'source': 'research', 'code': 'research', 'label': f'ИИ ищет в интернете: «{query}»',
                      'result_title': f'Исследование «{query}»', 'status': status, 'created_at': aware(row.created_at),
                      'started_at': aware(row.started_at), 'finished_at': aware(row.completed_at),
                      'error': (ERRORS.get(row.error_code) or human_error(row.progress)) if status == 'failed' else None,
                      'href': href if status == 'done' else None, 'page': href, 'notice_id': None})
    return items


def sync_label(kind, provider):
    noun, href = SYNC_KINDS.get(kind, ('данных', '/settings'))
    return f'Загрузка {noun} {PROVIDERS.get(provider, provider)}', href


def _syncs(db, user, at):
    if not {'integrations.read', 'sales.read'} & permissions(user):
        return []
    from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job
    rows = db.execute(select(Job, Account.provider).join(Account, Account.id == Job.account_id).where(
        Job.tenant_id == user['tenant_id'], Account.tenant_id == user['tenant_id'],
        or_(Job.status.in_(('queued', 'running', 'retry')), Job.updated_at >= at - SYNC_RECENT))
        .order_by(Job.updated_at.desc()).limit(40)).all()
    items, done = [], 0
    for job, provider in rows:
        if job.status == 'scheduled':
            continue
        if job.status == 'done':
            # Routine loads finish all day long: only the last few, and only fresh ones.
            if done >= SYNC_DONE_LIMIT or aware(job.updated_at) < at - SYNC_DONE:
                continue
            done += 1
        if job.status == 'queued' and job.next_attempt_at and aware(job.next_attempt_at) > at:
            continue  # a planned run in the future is not work in progress
        status = {'running': 'running', 'done': 'done', 'failed': 'failed', 'retry': 'queued', 'queued': 'queued'}.get(job.status, 'queued')
        label, href = sync_label(job.kind, provider)
        retry = job.status == 'retry'
        items.append({'id': job.id, 'source': 'sync', 'code': f'{provider}.{job.kind}', 'label': label, 'result_title': label,
                      'status': status, 'created_at': aware(job.created_at),
                      'started_at': aware(job.updated_at) if status == 'running' else None,
                      'finished_at': aware(job.updated_at) if status in ('done', 'failed') else None,
                      'error': human_error(job.error, sync=True) if status == 'failed' else None,
                      'note': ('Повтор после ошибки: ' + human_error(job.error, sync=True)) if retry and job.error else None,
                      'href': href if status == 'done' else None, 'page': href, 'notice_id': None})
        if len(items) >= 8:
            break
    return items


def queue(db, user):
    """The current person's background work: active first, then what finished recently."""
    at = now()
    since = at - AI_RECENT
    jobs = db.scalars(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.requested_by == user['id'],
        or_(AIJob.status.in_(('queued', 'running')), AIJob.created_at >= since))
        .order_by(AIJob.created_at.desc(), AIJob.id).limit(30))
    items = [_ai_item(db, job) for job in jobs] + _research(db, user, since) + _syncs(db, user, at)
    for item in items:
        item.setdefault('note', None)
    order = {'running': 0, 'queued': 1}
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    items.sort(key=lambda i: (order.get(i['status'], 2),
                              -((i['finished_at'] or i['started_at'] or i['created_at'] or epoch) - epoch).total_seconds()))
    return {'active': sum(i['status'] in ('queued', 'running') for i in items), 'items': items[:40], 'as_of': at}


# Bell: one personal notification when the person's own AI job finishes. The page that shows the
# result marks it read at once, so the bell only keeps it when the person had left that page.
def notify(db, job):
    if job.status not in ('done', 'failed') or not job.requested_by or (job.idempotency_key or '').startswith('system:'):
        return None
    if job.task_code in ('weekly_comment', 'import_mapping'):
        return None
    if job.task_code == 'table_ai_cell':
        from ..ai_table_models import AICellRun
        table_id = db.scalar(select(AICellRun.table_id).where(AICellRun.tenant_id == job.tenant_id, AICellRun.batch_id == job.subject_id).limit(1))
        batches = select(AICellRun.batch_id).where(AICellRun.tenant_id == job.tenant_id, AICellRun.table_id == table_id)
        busy = db.scalar(select(AIJob.id).where(AIJob.tenant_id == job.tenant_id, AIJob.task_code == job.task_code, AIJob.id != job.id,
            AIJob.requested_by == job.requested_by, AIJob.status.in_(('queued', 'running')), AIJob.subject_id.in_(batches)).limit(1))
        if busy:
            return None  # one notice when the whole run of the table is over
    _, title, _ = describe_ai(db, job)
    identity = notice_id(job.id)
    notice = db.get(Notification, identity)
    text = f"{title}: {'готово' if job.status == 'done' else 'ошибка'}"[:250]
    if notice is None:
        notice = Notification(id=identity, tenant_id=job.tenant_id, kind=NOTICE_KIND, object_ref=job.id, role='personal',
                              subject=job.requested_by, title=text, created_at=now(), last_event_at=now())
        db.add(notice)
    else:
        notice.title, notice.event_count, notice.last_event_at = text, notice.event_count + 1, now()
    return notice


def inbox_item(db, user, notice, result, job):
    """Projection of an «ai.job» notice for its owner; None hides it (job gone or not theirs)."""
    if job is None or job.tenant_id != user['tenant_id'] or job.requested_by != user['id']:
        return None
    _, title, href = describe_ai(db, job)
    failed = job.status == 'failed'
    result.update(title=notice.title, object_label=title, role_label='Личное', href=href, action_label='Открыть результат' if href else None,
                  description=human_error(job.error) if failed else 'Фоновая задача ИИ завершена — результат готов.',
                  status_label='Ошибка' if failed else 'Готово', priority='warning' if failed else 'normal')
    return result
