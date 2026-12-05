"""Queued model runs through the AI gateway (Codex by default).

A person asks for a draft; the job is queued with the subject reference only.
The runner (apps/worker/ai_jobs.py) rebuilds the input from the database,
calls the gateway and stores the validated output as a draft. Nothing is
written into business records until a person accepts the draft.
"""
import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Callable
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import case, func, select, update, text as sql_text
from sqlalchemy.orm import sessionmaker
from ..ai_job_models import AIJob
from ..ai_models import AIBudget, AIRouteConfig
from ..models import SKU, now
from ..security import permissions
from . import ai_global
from .ai_gateway import Gateway, GatewayRequest, units, user_key
from .operations import owned
from .supplier_research_contracts import TASK as SUPPLIER_TASK, TIMEOUT as SUPPLIER_TIMEOUT

LEASE = timedelta(minutes=10)
# Long web runs (measured 250–280 s each): two attempts of up to the route timeout (600 s) must finish inside one lease.
LONG_LEASE = {'idea_market_research': timedelta(minutes=25), SUPPLIER_TASK: timedelta(minutes=6)}
# Route values set when an admin turns a task on in «Настройки → ИИ».
ROUTE_DEFAULTS = {'idea_market_research': {'timeout_seconds': 600, 'retries': 1},
                  SUPPLIER_TASK: {'timeout_seconds': SUPPLIER_TIMEOUT, 'retries': 0}}


def lease(task_code):
    return LONG_LEASE.get(task_code, LEASE)
MAX_ATTEMPTS = 2
NOMINAL_LIMIT = Decimal(1000)  # Codex bills nothing per call; budgets only count calls.
ESTIMATE = Decimal('0.01')  # split across attempts by the gateway; the actual charge is 0
BANNED = ('лечит', 'лекарств', 'без аллергенов', '100%', '100 %', 'гарантиру', 'самый лучший', '№1', 'номер один')


def daily_limit():
    return int(os.getenv('AI_JOBS_DAILY_LIMIT', '200'))


def daily_used(db, tenant):
    return db.scalar(select(func.count()).select_from(AIJob).where(
        AIJob.tenant_id == tenant, AIJob.created_at >= now() - timedelta(days=1)))


def numbers_in(text):
    return {Decimal(n.replace(',', '.')) for n in re.findall(r'(?<!\w)-?\d+(?:[.,]\d+)?', text)}


# ---- content_draft: name, description and highlights for a marketplace card ----

class ContentDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    title: str = Field(min_length=10, max_length=120)
    description: str = Field(min_length=100, max_length=2000)
    highlights: list[str] = Field(min_length=3, max_length=6)
    missing: list[str] = Field(default_factory=list, max_length=8)


def content_source(db, user, sku_id):
    tenant = user['tenant_id']
    from ..food_models import FoodSpecification
    from ..sku_attribute_models import SKUAttribute
    from ..workspace_models import ContentCard
    sku = owned(db, SKU, sku_id, tenant)
    food = db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == tenant, FoodSpecification.sku_id == sku.id))
    attributes = {a.key: a.value for a in db.scalars(select(SKUAttribute).where(SKUAttribute.tenant_id == tenant, SKUAttribute.sku_id == sku.id))}
    card = db.scalar(select(ContentCard).where(ContentCard.tenant_id == tenant, ContentCard.sku_id == sku.id).order_by(ContentCard.updated_at.desc()))
    facts = {'Название': sku.name, 'Категория': sku.category, 'Бренд': sku.brand or None, 'Артикул': sku.code}
    if food:
        facts.update({'Состав': food.ingredients, 'Аллергены': ', '.join(food.allergens or []) or None,
                      'Энергетическая ценность, ккал/100 г': food.energy_kcal, 'Белки, г/100 г': food.protein_g,
                      'Жиры, г/100 г': food.fat_g, 'Углеводы, г/100 г': food.carbs_g, 'Масса нетто, г': food.net_weight_g,
                      'Срок годности, дней': food.shelf_life_days})
    from .sku_attributes import KEYS as operational_fields
    facts.update({f'Характеристика «{operational_fields.get(k, {}).get("label", k)}»': v for k, v in attributes.items()})
    if card:
        facts.update({'Текущее название карточки': card.title, 'Текущее описание': card.description})
    # Buyer-facing characteristics already published on WB and Ozon (composition, weight, shelf life, nutrition).
    from . import content_v2
    for listing in content_v2.product(db, user, sku.id).get('cards', []):
        market = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}.get(listing.get('provider'), listing.get('provider'))
        facts[f'Карточка {market}: название'] = listing.get('card_name')
        for fact in listing.get('facts') or []:
            facts.setdefault(f"{fact.get('label')}", fact.get('value'))
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in facts.items() if v not in (None, '', [], {})}


def content_prompt(facts):
    return ('Задача: подготовь черновик карточки товара для маркетплейса (Wildberries, Ozon) на русском языке.\n'
            'Используй только факты ниже. Если для хорошей карточки не хватает факта (состав, масса, срок годности, '
            'КБЖУ), не придумывай его, а перечисли в поле missing. Без медицинских обещаний, превосходных степеней '
            'и слов «лечит», «гарантируем», «100%». Название — до 120 символов: что это, ключевое свойство, масса или '
            'количество, если они есть в фактах. Описание — 3–5 коротких абзацев для покупателя; артикул и служебные '
            'поля в текст не включай. highlights — 3–6 коротких преимуществ.\n'
            'Схема ответа: {"title": str, "description": str, "highlights": [str], "missing": [str]}\n\n'
            'Факты о товаре (JSON):\n' + json.dumps(facts, ensure_ascii=False, indent=1))


def content_check(output: ContentDraft):
    text = json.dumps(output.model_dump(), ensure_ascii=False).casefold()
    hit = next((term for term in BANNED if term in text), None)
    if hit: raise ValueError(f'В тексте есть недопустимое обещание «{hit}»')


# ---- day_summary: a short written summary of yesterday for the person who asks ----

class DaySummary(BaseModel):
    model_config = ConfigDict(extra='forbid')
    headline: str = Field(min_length=10, max_length=160)
    points: list[str] = Field(min_length=3, max_length=5)
    first_step: str = Field(min_length=10, max_length=220)


def amount(value):
    return f'{int(round(Decimal(value))):,}'.replace(',', ' ')


def change(now_value, usual):
    now_value, usual = Decimal(now_value), Decimal(usual)
    return None if not usual else f'{int(round((now_value - usual) / usual * 100)):+d} %'


def day_source(db, user, subject_id):
    from .report_summary import fresh_user
    user = fresh_user(db, user)
    from .brief_v2 import brief
    from .marketplace_reports import today
    if subject_id != str(today()): raise HTTPException(422, 'Сводку можно подготовить только за сегодня')
    data = brief(db, user)
    facts = {'Дата сводки': subject_id, 'Вчера': data['day']}
    financial = 'finance.read' in permissions(user)
    for p in data['providers']:
        if not p['complete']:
            facts[p['name']] = 'нет данных: продажи за вчера загружены не полностью'
            continue
        if not financial:
            facts[p['name']] = f"Продано {p['units']} шт.; обычно {p['usual_units']} шт. " + ('' if p['complete'] else 'Данные неполные.')
            continue
        line = f"выручка {amount(p['revenue'])} ₽, продано {p['units']} шт.; обычно в этот день недели {amount(p['usual_revenue'])} ₽ и {p['usual_units']} шт."
        delta = change(p['revenue'], p['usual_revenue'])
        if delta and p['complete'] and p['usual_complete']: line += f' Изменение выручки к обычному дню: {delta}.'
        if not p['complete']: line += ' Данные за вчера загружены не полностью.'
        facts[p['name']] = line
    if financial:
        facts['Требует внимания'] = [f"{a['title']} — {a['note']}" for a in data['attention']]
    else:
        from .platform_myday import live_state
        facts['Мои задачи'] = [t['title'] for t in live_state(db, user, user['roles'][0]).get('tasks', {}).get('items', [])]
    if financial and 'marketplace_reports.read' in permissions(user):
        from datetime import timedelta
        from . import today_metrics
        m = today_metrics.report(db, user, today() - timedelta(days=1))
        if m.get('revenue') and m['revenue'].get('value') is not None:
            facts['Выручка за 30 дней'] = f"{amount(m['revenue']['value'])} ₽" + ('' if m['revenue'].get('complete') else ' (данные неполные)')
        if m.get('orders') and m['orders'].get('value') is not None:
            facts['Заказано за 30 дней'] = f"{m['orders']['value']} шт." + (f", {m['orders']['delta']} % к прошлым 30 дням" if m['orders'].get('delta') else '')
    return facts


def day_prompt(facts):
    return ('Задача: напиши короткую утреннюю сводку для руководителя продуктовой команды на русском языке.\n'
            'headline — одна фраза о главном за вчера. points — 3–5 пунктов: продажи по площадкам и самое важное из '
            '«Требует внимания», по убыванию важности. first_step — одно конкретное действие на сегодня. '
            'Используй только числа из фактов, в том же виде; новых чисел и процентов не вычисляй. '
            'Если данные неполные, скажи об этом.\n'
            'Схема ответа: {"headline": str, "points": [str], "first_step": str}\n\n'
            'Факты (JSON):\n' + json.dumps(facts, ensure_ascii=False, indent=1))


# ---- weekly_comment: two or three sentences above the Monday sales report in Telegram ----

class WeeklyComment(BaseModel):
    model_config = ConfigDict(extra='forbid')
    comment: str = Field(min_length=40, max_length=400)


def week_source(db, user, subject_id):
    if subject_id.startswith('context:'):
        return block_ai.source(db, user, subject_id.removeprefix('context:'))['values']
    if not user['id'].startswith('system:'):
        from .report_summary import fresh_user
        user = fresh_user(db, user)
        if 'finance.read' not in permissions(user): raise HTTPException(403, 'Для комментария к денежному отчёту нужны права на финансы')
    from . import telegram_report as tg
    try: until = date.fromisoformat(subject_id)
    except ValueError: raise HTTPException(422, 'Неделя указывается датой её последнего дня') from None
    r = tg.report(db, user['tenant_id'], until)
    return week_facts(r)


def week_facts(r):
    from . import telegram_report as tg
    # Figures in the same form as the message shows them, so the comment repeats them exactly.
    figure = lambda now, delta: f'{tg.money(now)}, {tg.percent(delta)}'
    total = r['total']
    facts = {'Период': tg.period(r['since'], r['until']), 'Сравнение с периодом': tg.period(r['previous_since'], r['previous_until']),
             'Итого ' + total['name']: figure(total['now'], total['change']) if total['now'] is not None else 'нет данных'}
    for channel in r['channels']:
        facts[channel['name']] = figure(channel['now'], channel['change']) if channel['complete'] else 'отчёт продаж пока недоступен'
        if channel['leaders']:
            facts['Топ товаров ' + channel['name']] = [f"{p['name']}: {figure(p['now'], p['change'])}" for p in channel['leaders']]
    if not r['complete']: facts['Данные'] = 'загружены не полностью'
    return facts


def week_prompt(facts):
    return ('Задача: напиши короткий комментарий к еженедельному отчёту о продажах для команды магазина, на русском языке.\n'
            'comment — 2–3 предложения: как изменились продажи в целом и по площадкам и какие товары выделяются ростом или '
            'падением. Стрелка ↑ — рост, ↓ — падение, «нет сравнения» — сравнить не с чем. Используй только числа из фактов, '
            'в том же виде; новых чисел и процентов не вычисляй. Без советов и причин, которых нет в данных. Если данные '
            'загружены не полностью, скажи об этом.\n'
            'Схема ответа: {"comment": str}\n\n'
            'Факты (JSON):\n' + json.dumps(facts, ensure_ascii=False, indent=1))


@dataclass(frozen=True)
class TaskSpec:
    code: str
    label: str
    permission: str          # needed to ask for and to see the draft
    subject_type: str
    data_class: str
    prompt_version: str
    schema: type[BaseModel]
    source: Callable         # (db, user, subject_id) -> facts; reads with the requester's rights
    prompt: Callable         # facts -> task text
    check: Callable = field(default=lambda output: None)
    personal: bool = False   # built with the requester's rights: only the requester sees it


from .ai_table_ai import BatchOutput, source as table_source, prompt as table_prompt, check as table_check

from .report_summary import Summary as ReportSummary, source as report_source, prompt as report_prompt
from .platform_feedback import ReplyDraft, source as feedback_source, prompt as feedback_prompt, check_reply
from . import insights_explain
from . import factory_ai
from . import idea_research
from . import idea_market_research, supplier_research, supplier_research_contracts, supplier_offer_ai
from . import supplier_offer_contracts
from .card_images import ImageResult, source as image_source, prompt as image_prompt
from . import report_ask, expense_ai
from . import block_ai, anomalies, article_suggest, price_advice

FACT_CHECKS = {'block_explain': block_ai.validate, 'anomaly_explain': block_ai.validate,
               'article_suggest': article_suggest.validate, 'price_advice': price_advice.validate}

from . import import_mapping

TASKS = {
    'import_mapping': TaskSpec('import_mapping', 'Сопоставление колонок импорта', '', 'import', 'internal',
                               'import_mapping.v1', import_mapping.ImportMapping, import_mapping.source, import_mapping.prompt, import_mapping.check, personal=True),
    'block_explain': TaskSpec('block_explain', 'Объяснение блока («Почему?»)', 'reports.read', 'block', 'internal',
                              'block_explain.v1', block_ai.Explanation, block_ai.source, block_ai.prompt, personal=True),
    'anomaly_explain': TaskSpec('anomaly_explain', 'Объяснение резких скачков и падений', 'reports.read', 'day', 'internal',
                                'anomaly_explain.v1', block_ai.Explanation, anomalies.source, anomalies.prompt, personal=True),
    'article_suggest': TaskSpec('article_suggest', 'Подсказка статей из таблиц', 'finance.write', 'finance_labels', 'internal',
                                'article_suggest.v1', article_suggest.Suggestions, article_suggest.source, article_suggest.prompt,
                                article_suggest.check, personal=True),
    'price_advice': TaskSpec('price_advice', 'Рекомендация цены', 'catalog.write', 'sku', 'internal',
                             'price_advice.v1', price_advice.Advice, price_advice.source, price_advice.prompt, personal=True),
    'change_explain': TaskSpec('change_explain', 'Объяснение изменения продаж', 'reports.read', 'insight', 'internal',
                               'change_explain.v1', insights_explain.Explanation, insights_explain.source, insights_explain.prompt, personal=True),
    'content_draft': TaskSpec('content_draft', 'Черновик карточки товара', 'content.write', 'sku', 'internal',
                              'content_draft.v1', ContentDraft, content_source, content_prompt, content_check),
    'card_content': TaskSpec('card_content', 'Контент под категорию площадки', 'content.write', 'factory_card', 'internal',
                            'card_content.v1', factory_ai.CardContent, factory_ai.source, factory_ai.prompt, personal=True),
    'card_category': TaskSpec('card_category', 'Подсказка категории карточки', 'content.write', 'factory_card', 'internal',
                             'card_category.v1', factory_ai.CardCategory, factory_ai.source, factory_ai.category_prompt, personal=True),
    'day_summary': TaskSpec('day_summary', 'Сводка дня', 'tasks.read', 'day', 'internal',
                            'day_summary.v1', DaySummary, day_source, day_prompt, personal=True),
    'weekly_comment': TaskSpec('weekly_comment', 'Комментарий к отчёту в Telegram', 'marketplace_reports.read', 'week',
                               'internal', 'weekly_comment.v1', WeeklyComment, week_source, week_prompt),
    'table_ai_cell': TaskSpec('table_ai_cell', 'ИИ-колонка таблицы', 'tables.write', 'table_batch', 'internal',
                              'table_ai_cell.v2', BatchOutput, table_source, table_prompt, table_check, personal=True),
    'report_summary': TaskSpec('report_summary', 'Вывод по отчёту', 'reports.read', 'report', 'internal',
                               'report_summary.v1', ReportSummary, report_source, report_prompt, personal=True),
    # Owner consent of 14.11.2026 covers customer free text for these two
    # purposes. Other PD tasks retain the gateway's existing region policy.
    'review_reply': TaskSpec('review_reply', 'Черновик ответа на отзыв', 'reviews.write', 'feedback', 'internal',
                            'review_reply.v1', ReplyDraft, feedback_source, feedback_prompt, check_reply, personal=True),
    'question_answer': TaskSpec('question_answer', 'Черновик ответа на вопрос', 'reviews.write', 'feedback', 'internal',
                               'question_answer.v1', ReplyDraft, feedback_source, feedback_prompt, check_reply, personal=True),
    'card_images': TaskSpec('card_images', 'Фон и сцена карточки', 'content.write', 'design_revision', 'internal',
                            'card_images.v1', ImageResult, image_source, image_prompt, personal=True),
    'nl_report_query': TaskSpec('nl_report_query', 'Вопрос к данным → отчёт', 'reports.read', 'report_question', 'internal',
                                'nl_report_query.v1', report_ask.Proposal, report_ask.source, report_ask.prompt, report_ask.check, personal=True),
    'expense_classify': TaskSpec('expense_classify', 'Статьи для неразнесённых расходов', 'finance.write', 'expense_period', 'internal',
                                 'expense_classify.v1', expense_ai.Proposals, expense_ai.source, expense_ai.prompt, expense_ai.check),
    'idea_research': TaskSpec('idea_research', 'Вывод по идее', 'ideas.read', 'idea', 'internal',
                              'idea_research.v1', idea_research.ResearchSummary, idea_research.source, idea_research.prompt, personal=True),
    SUPPLIER_TASK: TaskSpec(SUPPLIER_TASK, supplier_research_contracts.LABEL, 'ideas.write', 'supplier_research_brief',
                            'public', 'supplier_deep_research.v1', supplier_research_contracts.SupplierResearchResult,
                            supplier_research.source, supplier_research.prompt),
    supplier_offer_ai.LETTER: TaskSpec(supplier_offer_ai.LETTER, 'Черновик письма поставщику',
                                     'supplier_research.manage', 'supplier_idea_rfq', 'internal', 'supplier_rfq_draft.v1',
                                     supplier_offer_contracts.LetterDraft, supplier_offer_ai.letter_source,
                                     supplier_offer_ai.letter_prompt, personal=True),
    supplier_offer_ai.QUOTE: TaskSpec(supplier_offer_ai.QUOTE, 'Разбор коммерческого предложения',
                                    'supplier_research.manage', 'supplier_idea_offer', 'internal', 'supplier_quote_extract.v1',
                                    supplier_offer_contracts.QuoteDraft, supplier_offer_ai.quote_source,
                                    supplier_offer_ai.quote_prompt, personal=True),
    # IR23: Codex with live web search; numbers are grounded by idea_market_research.ground() in the gateway.
    'idea_market_research': TaskSpec('idea_market_research', idea_market_research.LABEL, 'ideas.write', 'idea', 'internal',
                                     'idea_market_research.v1', idea_market_research.MarketReport, idea_market_research.source,
                                     idea_market_research.prompt),
}


def authorized(task, user):
    if task.code == SUPPLIER_TASK:
        return supplier_research.can_edit(user)
    if task.code == 'import_mapping':
        return any(p in permissions(user) for p in import_mapping.wizard.RIGHTS.values())
    return task.permission in permissions(user)


def spec(task_code):
    task = TASKS.get(task_code)
    if task is None: raise HTTPException(404, 'Неизвестная ИИ-задача')
    return task


def route(db, tenant, task):
    return db.scalar(select(AIRouteConfig).where(AIRouteConfig.tenant_id == tenant, AIRouteConfig.task_code == task.code,
                                                 AIRouteConfig.data_class == task.data_class))


def ensure_budget(db, tenant, scope, key):
    if db.scalar(select(AIBudget.id).where(AIBudget.tenant_id == tenant, AIBudget.scope == scope, AIBudget.scope_key == key)): return
    db.add(AIBudget(tenant_id=tenant, scope=scope, scope_key=key, monthly_limit=NOMINAL_LIMIT, monthly_limit_units=units(NOMINAL_LIMIT)))
    db.flush()


def present(job):
    return {'id': job.id, 'task_code': job.task_code, 'subject_id': job.subject_id, 'status': job.status,
            'result': job.result if job.status == 'done' else None, 'error': job.error if job.status == 'failed' else None,
            'decision': job.decision, 'rating': job.rating, 'created_at': job.created_at.isoformat(),
            'finished_at': job.finished_at.isoformat() if job.finished_at else None}


def enqueue(db, user, task_code, subject_id, key, *, supplier_workflow=False):
    task = spec(task_code)
    if task_code in {SUPPLIER_TASK, *supplier_offer_ai.TASKS} and not supplier_workflow:
        raise HTTPException(422, 'Запускайте задачу из карточки идеи')
    if not authorized(task, user): raise HTTPException(403, 'Недостаточно прав для этой ИИ-задачи')
    ai_global.require_enabled(db, user['tenant_id'])
    config = route(db, user['tenant_id'], task)
    if task_code == 'card_images':
        from .codex_runner import enabled
        if not enabled(): raise HTTPException(503, 'Раннер изображений Codex недоступен')
    elif config is None or not config.enabled: raise HTTPException(409, 'ИИ-функция выключена. Включите её в настройках ИИ')
    existing = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.idempotency_key == key))
    if existing:
        if (existing.task_code, existing.subject_id) != (task_code, subject_id): raise HTTPException(409, 'Ключ уже использован для другой задачи')
        return visible(db,user,existing.id) if task.personal else existing
    task.source(db, user, subject_id)  # 404 for a subject of another tenant, before anything is queued
    pending = db.scalar(select(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.task_code == task_code,
                                            AIJob.subject_id == subject_id, AIJob.status.in_(('queued', 'running')),
                                            *([AIJob.requested_by == user['id']] if task.personal else [])))
    if pending: return pending
    if daily_used(db, user['tenant_id']) >= daily_limit():
        raise HTTPException(429, 'Достигнут суточный лимит ИИ-запросов организации. Попробуйте завтра')
    for scope, scope_key in (('tenant', '*'), ('task', task_code), ('user', user_key(user['id']))):
        ensure_budget(db, user['tenant_id'], scope, scope_key)
    from .ai_gateway import lock_budgets
    for budget, ledger in lock_budgets(db, user['tenant_id'], task_code, user_key(user['id']), now().strftime('%Y-%m')):
        if ledger.spent_units + ledger.reserved_units + units(ESTIMATE) > budget.monthly_limit_units:
            raise HTTPException(409, 'Месячный бюджет ИИ исчерпан. Обратитесь к администратору')
    job = AIJob(tenant_id=user['tenant_id'], task_code=task_code, subject_type=task.subject_type, subject_id=subject_id,
                requested_by=user['id'], roles=list(user['roles']), idempotency_key=key, status='queued', attempts=0)
    db.add(job); db.flush()
    return job


def visible(db, user, job_id):
    job = owned(db, AIJob, job_id, user['tenant_id'])
    task = spec(job.task_code)
    if job.task_code == SUPPLIER_TASK:
        supplier_research.guard(user, 'read')
        if not supplier_research.job_run(db, job):
            raise HTTPException(404, 'Поиск не найден')
        return job
    if not authorized(task, user): raise HTTPException(403, 'Недостаточно прав')
    if task.personal and job.requested_by != user['id']: raise HTTPException(404, 'Черновик не найден')
    if job.task_code in supplier_offer_ai.TASKS:
        current_user = supplier_offer_ai.checked_user(db, user)
        supplier_offer_ai.assert_subject_visible(db, current_user, job)
    if job.task_code == 'import_mapping': task.source(db, user, job.subject_id)
    if job.task_code in ('anomaly_explain', 'day_summary'):
        from .report_summary import fresh_user
        user = fresh_user(db, user)
        if 'finance.read' in permissions({'roles': job.roles}) and 'finance.read' not in permissions(user):
            raise HTTPException(403, 'Права на финансовый черновик изменились')
    if job.task_code == 'weekly_comment':
        week_source(db, user, job.subject_id)
    if job.task_code in FACT_CHECKS:
        task.source(db, user, job.subject_id)
    if job.task_code == 'change_explain':
        insights_explain.source(db, user, job.subject_id)
    if job.task_code == 'idea_research':
        idea_research.source(db, user, job.subject_id)
    if job.task_code == idea_market_research.TASK:
        # The report is shared on the idea; a finance requester's draft is not for viewers without finance.read.
        if 'finance.read' in permissions({'roles': job.roles}) and 'finance.read' not in permissions(user):
            raise HTTPException(403, 'Исследование содержит финансовые данные')
    if job.task_code in ('card_content', 'card_category'):
        factory_ai.source(db, user, job.subject_id)
    if job.task_code == 'table_ai_cell':
        from .ai_table_ai import Run, Column
        from .ai_tables import table, restricted_columns
        run = db.scalar(select(Run).where(Run.tenant_id == user['tenant_id'], Run.job_id == job.id))
        if run is None: raise HTTPException(404, 'Пакет не найден')
        obj = table(db, user, run.table_id)
        cols = list(db.scalars(select(Column).where(Column.tenant_id == obj.tenant_id, Column.table_id == obj.id)))
        hidden = restricted_columns(db, user, cols)
        if any(c.id == run.column_id and c.key in hidden for c in cols): raise HTTPException(403, 'Нет доступа к исходным полям ИИ-колонки')
    if job.task_code == 'report_summary':
        from .report_summary import source
        source(db, user, job.subject_id)  # fresh report/source/finance/payroll ACL
    if job.task_code == 'nl_report_query':
        report_ask.own_question(db, user, job.subject_id)
    if job.task_code in ('review_reply', 'question_answer'):
        feedback_source(db, user, job.subject_id)
    if job.task_code == 'card_images':
        image_source(db, user, job.subject_id)
    return job


def claim(db):
    """The oldest queued job, or a running one whose lease expired."""
    at = now()
    if db.bind.dialect.name == 'postgresql':
        # Serialize the short claim transaction across worker processes. This
        # closes the race between checking the global image slot and claiming it.
        db.execute(sql_text('SELECT pg_advisory_xact_lock(7310, 10)'))
    image_running = db.scalar(select(AIJob.id).where(AIJob.task_code == 'card_images', AIJob.status == 'running', AIJob.lease_until >= at).limit(1))
    # One web research at a time: it holds a runner slot for minutes.
    web_tasks = (idea_market_research.TASK, SUPPLIER_TASK)
    research_running = db.scalar(select(AIJob.id).where(AIJob.task_code.in_(web_tasks), AIJob.status == 'running', AIJob.lease_until >= at).limit(1))
    query = select(AIJob).where((AIJob.status == 'queued') | ((AIJob.status == 'running') & (AIJob.lease_until < at))) \
        .where(AIJob.task_code != 'card_images' if image_running else True) \
        .where(AIJob.task_code.not_in(web_tasks) if research_running else True) \
        .order_by(case((AIJob.task_code.in_(('day_summary', 'review_reply', 'question_answer', 'block_explain', 'price_advice', 'anomaly_explain')), 0), (AIJob.task_code.in_(('content_draft', 'card_content', 'card_category', 'card_images')), 1),
                       (AIJob.task_code == 'table_ai_cell', 2), else_=3), AIJob.created_at).limit(1)
    if db.bind.dialect.name == 'postgresql': query = query.with_for_update(skip_locked=True)
    job = db.scalar(query)
    if job is None: return None
    if job.task_code == 'card_images' and job.attempts:
        # An expired image lease is uncertain; images are never regenerated automatically.
        job.status, job.error, job.finished_at = 'failed', 'Генерация прервалась. Повторите вручную.', at
        report_audit(db, job)
        db.commit(); return claim(db)
    if job.task_code == SUPPLIER_TASK and job.attempts:
        job.status, job.error, job.finished_at, job.lease_until = 'failed', 'Поиск прерван. Повторите вручную.', at, None
        supplier_research.transition(db, job, supplier_research.job_run(db, job, lock=True))
        report_audit(db, job)
        db.commit()
        return claim(db)
    if job.attempts >= MAX_ATTEMPTS:
        job.status, job.error, job.finished_at = 'failed', 'Модель не ответила за отведённое время', at
        if job.task_code == 'table_ai_cell':
            from .ai_table_ai import mark
            mark(db, job, 'failed')
        if job.task_code == idea_market_research.TASK:
            idea_market_research.complete(db, job, {}, None)
        report_audit(db,job)
        db.commit(); return claim(db)
    job.status, job.lease_until, job.attempts = 'running', at + lease(job.task_code), job.attempts + 1
    if job.task_code == 'table_ai_cell':
        from .ai_table_ai import mark
        mark(db, job, 'running')
    if job.task_code == SUPPLIER_TASK:
        supplier_research.mark_running(db, job)
    report_audit(db,job)
    db.commit()
    return job.id


FAILURES = {'output_validation_failed': 'Ответ модели не прошёл проверку: в нём есть числа или поля, которых нет в данных',
            'provider_failure': 'Codex не смог ответить. Попробуйте позже',
            'billing_uncertain': 'Codex не ответил вовремя', 'route_changed': 'Настройки ИИ изменились во время работы'}


def report_audit(db,job):
    from .platform_jobs import notify
    notify(db, job)
    if job.task_code in FACT_CHECKS or job.task_code in ('day_summary', 'weekly_comment'):
        from .audit import log
        log(db, {'id': job.requested_by, 'tenant_id': job.tenant_id}, 'ai.job_status',
            {'job_id': job.id, 'task_code': job.task_code, 'status': job.status})
    if job.task_code == 'change_explain':
        from .audit import log
        log(db, {'id': job.requested_by, 'tenant_id': job.tenant_id}, 'insights.explain_status',
            {'job_id': job.id, 'subject': job.subject_id, 'status': job.status})
    if job.task_code == SUPPLIER_TASK:
        from .audit import log
        log(db, {'id': job.requested_by, 'tenant_id': job.tenant_id}, 'supplier_research.job_status',
            {'job_id': job.id, 'brief_id': job.subject_id, 'status': job.status})
    if job.task_code in supplier_offer_ai.TASKS:
        from .audit import log
        log(db, {'id': job.requested_by, 'tenant_id': job.tenant_id}, 'supplier_offer.ai_status',
            {'job_id': job.id, 'task_code': job.task_code, 'status': job.status})
    if job.task_code in ('idea_research', idea_market_research.TASK):
        from .audit import log
        log(db, {'id': job.requested_by, 'tenant_id': job.tenant_id},
            'idea.research_status' if job.task_code == 'idea_research' else 'idea.market_research_status',
            {'job_id': job.id, 'subject_id': job.subject_id, 'status': job.status})
    if job.task_code in ('card_content', 'card_category'):
        from .audit import log
        log(db, {'id': job.requested_by, 'tenant_id': job.tenant_id}, 'factory.ai_status',
            {'job_id': job.id, 'task_code': job.task_code, 'status': job.status})
    if job.task_code == 'card_images':
        from .audit import log
        log(db, {'id': job.requested_by, 'tenant_id': job.tenant_id}, 'editor.image_status',
            {'job_id': job.id, 'status': job.status})
    if job.task_code in ('report_summary', 'review_reply', 'question_answer'):
        from .audit import log
        log(db,{'id':job.requested_by,'tenant_id':job.tenant_id},'reports.summary_status' if job.task_code == 'report_summary' else 'review.ai_draft_status',
            {'job_id':job.id,'subject_id':job.subject_id,'status':job.status})


async def run(session_factory: sessionmaker, providers, job_id):
    with session_factory() as db:
        task_code = db.get(AIJob, job_id).task_code
    if task_code == SUPPLIER_TASK:
        return await supplier_research.run_job(session_factory, providers, job_id)
    if task_code == 'card_images':
        from .card_images import run as run_images
        return await run_images(session_factory, job_id)
    with session_factory() as db:
        job = db.get(AIJob, job_id)
        task = spec(job.task_code)
        try:
            facts = task.source(db, {'id': job.requested_by, 'tenant_id': job.tenant_id, 'roles': job.roles, 'demo': False}, job.subject_id)
        except HTTPException as error:
            job.status, job.error, job.finished_at = 'failed', str(error.detail), now()
            if job.task_code == 'table_ai_cell':
                from .ai_table_ai import mark
                mark(db, job, 'failed')
            if job.task_code == idea_market_research.TASK:
                idea_market_research.complete(db, job, {}, None)
            report_audit(db,job)
            db.commit(); return
        try:
            text = task.prompt(facts)
            if job.task_code in FACT_CHECKS and len(text) > 20000:
                raise HTTPException(422, 'Слишком много фактов: сократите контекст ИИ')
            allowed_numbers = set() if job.task_code == supplier_offer_ai.QUOTE else numbers_in(text)
            if job.task_code == 'import_mapping':
                # Confidence is a model score, not a financial fact. Keep the
                # gateway's numeric guard for every other output number.
                allowed_numbers |= {Decimal(n) / 100 for n in range(101)}
            if job.task_code in ('block_explain', 'anomaly_explain'):
                allowed_numbers |= block_ai.tokens(facts)
            if job.task_code == 'table_ai_cell' and facts.get('kind') == 'score':
                # A 0–100 score is the model's own judgement, like import confidence; its reason is checked per row.
                allowed_numbers |= {Decimal(n) for n in range(101)}
            if len(allowed_numbers) > 500:
                raise HTTPException(422, 'Слишком много числовых значений: сократите контекст ИИ')
        except HTTPException as error:
            job.status, job.error, job.finished_at, job.lease_until = 'failed', str(error.detail), now(), None
            if job.task_code == 'table_ai_cell':
                from .ai_table_ai import mark
                mark(db, job, 'failed')
            if job.task_code == idea_market_research.TASK:
                idea_market_research.complete(db, job, {}, None)
            report_audit(db, job)
            db.commit(); return
        identity = {'id': job.requested_by, 'tenant_id': job.tenant_id, 'roles': job.roles}
        request = GatewayRequest(task_code=task.code, data_class=task.data_class, operation='complete', prompt_version=task.prompt_version,
                                 input_text=text[:20000], estimated_cost=ESTIMATE,
                                 allowed_numbers=allowed_numbers,
                                 idempotency_key=f'job:{job.id}:{job.attempts}')
    try:
        outcome = await Gateway(session_factory, providers).invoke(identity, request, task.schema)
    except (HTTPException, PermissionError):
        with session_factory() as db:
            job = db.get(AIJob, job_id)
            job.status, job.error, job.finished_at, job.lease_until = 'failed', 'Бюджет ИИ исчерпан или маршрут недоступен', now(), None
            if job.task_code == 'table_ai_cell':
                from .ai_table_ai import mark
                mark(db, job, 'failed')
            if job.task_code == idea_market_research.TASK:
                idea_market_research.complete(db, job, {}, None)
            report_audit(db,job)
            db.commit()
        return
    with session_factory() as db:
        job = db.get(AIJob, job_id)
        job.call_id = outcome.call.get('id')
        if outcome.output is None:
            job.status, job.error = 'failed', FAILURES.get(outcome.call.get('failure_code') or '', 'Модель не дала ответ')
        else:
            try:
                task.check(outcome.output)
                if job.task_code == 'import_mapping':
                    current = task.source(db, identity, job.subject_id)
                    import_mapping.validate_output(current, outcome.output)
                if job.task_code in FACT_CHECKS:
                    current_facts = task.source(db, identity, job.subject_id)
                    FACT_CHECKS[job.task_code](facts, outcome.output)
                    FACT_CHECKS[job.task_code](current_facts, outcome.output)
                if job.task_code == 'change_explain':
                    insights_explain.validate_output(facts, outcome.output)
                if job.task_code in ('card_content', 'card_category'):
                    factory_ai.validate_output(db, identity, job, outcome.output)
                if job.task_code in supplier_offer_ai.TASKS:
                    task.source(db, identity, job.subject_id)
                    if job.task_code == supplier_offer_ai.LETTER:
                        supplier_offer_ai.letter_check(facts, outcome.output, allowed_numbers)
                    else:
                        supplier_offer_ai.quote_check(facts, outcome.output)
                    job.status, job.result = 'done', outcome.output.model_dump(mode='json')
                else:
                    job.status, job.result = 'done', outcome.output.model_dump()
            except (ValueError, HTTPException) as error:
                job.status, job.result, job.error = 'failed', None, str(error.detail) if isinstance(error, HTTPException) else str(error)
        if job.task_code in ('report_summary', 'review_reply', 'question_answer', 'idea_research', 'change_explain', idea_market_research.TASK) and job.status == 'done':
            try:
                task.source(db, {'id': job.requested_by, 'tenant_id': job.tenant_id, 'roles': job.roles, 'demo': False}, job.subject_id)
            except HTTPException:
                job.status, job.result, job.error = 'failed', None, 'Права на отчёт изменились' if job.task_code == 'report_summary' else 'Права автора ИИ-запроса изменились'
        job.finished_at, job.lease_until = now(), None
        if job.task_code == 'table_ai_cell':
            from .ai_table_ai import complete, mark
            if job.status == 'done':
                try:
                    with db.begin_nested(): complete(db, job)
                except (HTTPException, ValueError):
                    job.status, job.error, job.result = 'failed', 'Ответ ИИ не прошёл проверку таблицы или права изменились', None
            if job.status == 'failed': mark(db, job, 'failed')
        if job.task_code == idea_market_research.TASK:
            idea_market_research.complete(db, job, facts, outcome.call)
        report_audit(db,job)
        db.commit()


async def system_draft(session_factory, providers, tenant, task_code, subject_id, actor):
    """A draft the system asks for itself, with nobody to accept it: only when the admin turned the task on.
    A finished draft for this subject is reused, so a retry later the same morning does not ask the model again."""
    task = spec(task_code)
    with session_factory() as db:
        if not ai_global.is_enabled(db, tenant):
            return None
        config = route(db, tenant, task)
        if config is None or not config.enabled: return None
        done = db.scalar(select(AIJob).where(AIJob.tenant_id == tenant, AIJob.task_code == task_code, AIJob.subject_id == subject_id,
                                             AIJob.status == 'done').order_by(AIJob.created_at.desc()).limit(1))
        if done: return done.result
        for scope, scope_key in (('tenant', '*'), ('task', task_code), ('user', user_key(actor))):
            ensure_budget(db, tenant, scope, scope_key)
        # Leased as running so the queue runner does not pick it up while this call works on it.
        job = AIJob(tenant_id=tenant, task_code=task_code, subject_type=task.subject_type, subject_id=subject_id, requested_by=actor,
                    roles=[], idempotency_key=f'system:{uuid.uuid4()}', status='running', attempts=1, lease_until=now() + lease(task_code))
        db.add(job); db.commit(); job_id = job.id
    await run(session_factory, providers, job_id)
    with session_factory() as db:
        job = db.get(AIJob, job_id)
        return job.result if job.status == 'done' else None


def decide(db, user, job, decision, rating=None):
    if job.task_code == 'table_ai_cell': raise HTTPException(422, 'Принимайте предложения через таблицу')
    if job.status != 'done': raise HTTPException(409, 'Черновик ещё не готов')
    changed = db.execute(update(AIJob).where(AIJob.tenant_id == user['tenant_id'], AIJob.id == job.id, AIJob.decision.is_(None))
                         .values(decision=decision, rating=rating, updated_at=now()), execution_options={'synchronize_session': False})
    if not changed.rowcount: raise HTTPException(409, 'Решение по черновику уже принято')


JOURNAL_DAYS = 30


def journal(db, tenant, days=JOURNAL_DAYS, recent=20):
    """Per-task counts, decisions and the typical wait for the admin; statuses only,
    never the drafts themselves (a day summary is personal to its author)."""
    since = now() - timedelta(days=days)
    rows = db.scalars(select(AIJob).where(AIJob.tenant_id == tenant, AIJob.created_at >= since).order_by(AIJob.created_at.desc())).all()
    tasks = []
    for task in TASKS.values():
        own = [job for job in rows if job.task_code == task.code]
        waits = sorted((job.finished_at - job.created_at).total_seconds() for job in own if job.status == 'done' and job.finished_at)
        tasks.append({'code': task.code, 'label': task.label, 'total': len(own),
                      'done': sum(job.status == 'done' for job in own), 'failed': sum(job.status == 'failed' for job in own),
                      'accepted': sum(job.decision == 'accepted' for job in own), 'rejected': sum(job.decision == 'rejected' for job in own),
                      'median_seconds': round(waits[len(waits) // 2]) if waits else None})
    labels = {task.code: task.label for task in TASKS.values()}
    return {'days': days, 'tasks': tasks,
            'recent': [{'id': job.id, 'task_code': job.task_code, 'label': labels.get(job.task_code, job.task_code), 'status': job.status,
                        'created_at': job.created_at.isoformat(), 'finished_at': job.finished_at.isoformat() if job.finished_at else None,
                        'decision': job.decision, 'error': job.error if job.status == 'failed' else None} for job in rows[:recent]]}
