"""The action log in words: who changed what and when, by area. Automatic
background events are hidden unless asked for."""
from datetime import datetime, timedelta, timezone
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Audit
from ..workspace_models import Employee
from ..security import ROLES
from . import ai_global, ai_jobs
from .sku_lifecycle import REASONS as SKU_STATUS_REASONS

AREAS = {'tasks': 'Задачи', 'products': 'Товары', 'sales': 'Продажи', 'supply': 'Закупки и склад', 'finance': 'Финансы', 'team': 'Команда', 'system': 'Система'}
PREFIX = [('task', 'tasks'), ('approval', 'tasks'), ('process', 'team'), ('employee', 'team'), ('knowledge', 'team'), ('team', 'team'),
          ('purchase', 'supply'), ('supplier', 'supply'), ('contract', 'supply'), ('shipment', 'supply'), ('inventory', 'supply'), ('procurement', 'supply'), ('rfq', 'supply'), ('sample', 'supply'),
          ('payout', 'finance'), ('wb_finance', 'finance'), ('calculation', 'finance'), ('finance', 'finance'), ('order_payment', 'finance'), ('cash', 'finance'),
          ('review', 'sales'), ('sales', 'sales'), ('price', 'sales'), ('marketplace_report', 'sales'), ('ads', 'sales'), ('promo', 'sales'),
          ('catalog', 'products'), ('assortment', 'products'), ('product', 'products'), ('design', 'products'), ('content', 'products'), ('quality', 'products'), ('idea', 'products')]
WORDS = {
    'ai.global_disabled': 'Выключил все ИИ-функции',
    'ai.global_enabled': 'Восстановил ИИ-функции',
    'ai.task_configured': 'Изменил состояние ИИ-функции',
    'platform.prefs.updated': 'Изменены настройки отображения',
    'modules.visibility_updated': 'Изменил видимость модулей',
    'wb_finance.report_imported': 'Загрузил полный отчёт WB из файла',
    'calculation.import_created': 'Загрузил документ в расчётный центр',
    'calculation.source_resolved': 'Проверил связь строки документа',
    'calculation.cost_created': 'Сохранил версию стоимости',
    'calculation.record_created': 'Сохранил расчёт',
    'calculation.candidate_promoted': 'Передал кандидата в разработку',
    'calculation.budget_saved': 'Сохранил расчёт бюджета',
    'calculation.forecast_saved': 'Сохранил прогноз',
    'calculation.settings_changed': 'Изменил параметр расчётов',
    'calculation.order_draft_created': 'Подготовил черновик заказа из расчёта',
    'task.created': 'Поставил задачу', 'task.status_changed': 'Изменил статус задачи', 'task.assigned': 'Назначил исполнителя', 'tasks.exported': 'Выгрузил задачи',
    'purchase.created': 'Создал заказ поставщику', 'purchase.changed': 'Изменил заказ поставщику', 'purchase.received': 'Принял заказ на склад',
    'supplier.created': 'Добавил поставщика', 'supplier.status_changed': 'Перевёл поставщика на другой этап', 'supplier.quote_created': 'Внёс коммерческое предложение',
    'contract.created': 'Внёс договор', 'contract.edited': 'Изменил договор', 'contract.submit': 'Отправил договор на согласование', 'contract.approve': 'Согласовал договор', 'contract.reject': 'Отклонил договор', 'contract.sign': 'Зафиксировал подписание договора',
    'inventory.quarantine_changed': 'Изменил карантин партии', 'inventory.disposal_created': 'Создал заявку на списание',
    'employee.created': 'Добавил сотрудника', 'employee.updated': 'Изменил сотрудника', 'process.created': 'Описал процесс', 'process.updated': 'Изменил процесс', 'process.launched': 'Запустил процесс', 'process.cancelled': 'Остановил запуск процесса',
    'review.draft_saved': 'Сохранил черновик ответа', 'review.answered_in_cabinet': 'Отметил ответ на отзыв', 'review.template_saved': 'Изменил шаблон ответа', 'review.imported': 'Загрузил отзыв',
    'marketplace_report.read': 'Открыл отчёт о продажах', 'marketplace_report.exported': 'Скачал отчёт о продажах', 'marketplace_report.sync_requested': 'Запросил загрузку отчётов',
    'quality.document_added': 'Добавил документ качества', 'products.exported': 'Выгрузил товары', 'assortment.sku_created': 'Создал товар из каталога площадки', 'assortment.offer_linked': 'Связал товар с карточкой площадки',
    'catalog.matrix_applied': 'Применил изменения из матрицы',
    'catalog.matrix_decision': 'Принял решение по матрице',
    'catalog.code_released': 'Освободил старый код товара',
    'catalog.archived': 'Отправил товар в архив',
    'catalog.paused': 'Поставил товар на паузу',
    'catalog.restored': 'Восстановил товар',
    'approval.gate_consumed': 'Использовал согласование', 'catalog.created': 'Добавил товар'}
NOISE = ('workspace.signals_evaluated', 'sla.alerts_created', 'marketplace_report.read')
SHOWN = ('title', 'name', 'number', 'reference', 'status', 'quantity', 'reason', 'note')


def area(action):
    return next((a for p, a in PREFIX if action.startswith(p)), 'system')


def who(actor, people):
    if actor in people: return people[actor], True
    if actor.startswith('demo:'): return ROLES.get(actor[5:], actor[5:])+' (демо)', True
    if actor.startswith('system:') or actor.startswith('local-'): return 'Система', False
    if actor.startswith('local:'): return 'Сотрудник', True
    return actor, True


def facts(detail):
    if not isinstance(detail, dict): return []
    out = []
    for k in SHOWN:
        v = detail.get(k)
        if isinstance(v, (str, int, float)) and str(v).strip() and len(str(v)) <= 120: out.append(str(v))
        if len(out) >= 3: break
    return out


def ai_facts(action, detail):
    if action == ai_global.TASK_CONFIGURED:
        codes = [detail.get('task_code')]
    else:
        codes = detail.get('task_codes', [])
    return [ai_jobs.TASKS[code].label if code in ai_jobs.TASKS else ai_global.OTHER_TASK_LABELS.get(code, 'Другая ИИ-функция')
            for code in codes]


def listing(db, user, people_only=True, area_key=None, days=30, q=None, before=None):
    tenant = user['tenant_id']
    people = {e.subject: e.name for e in db.scalars(select(Employee).where(Employee.tenant_id == tenant, Employee.subject.is_not(None)))}
    since = datetime.now(timezone.utc)-timedelta(days=days)
    query = select(Audit).where(Audit.tenant_id == tenant, Audit.created_at >= since)
    if before:
        try: query = query.where(Audit.created_at < datetime.fromisoformat(before))
        except ValueError: raise HTTPException(422, 'Неверная дата')
    if people_only: query = query.where(Audit.action.not_in(NOISE), ~Audit.actor.like('system:%'), ~Audit.actor.like('local-%'))
    words = [w for w in (q or '').casefold().split() if w]
    items, scanned, last = [], 0, None
    for row in db.scalars(query.order_by(Audit.created_at.desc(), Audit.id.desc()).limit(2000)):
        scanned += 1; last = row.created_at
        a = area(row.action)
        if area_key and a != area_key: continue
        name, person = who(row.actor, people)
        text = WORDS.get(row.action, 'Служебное изменение')
        detail = row.detail
        if row.action in ('catalog.archived', 'catalog.paused', 'catalog.restored') and isinstance(detail, dict):
            reason = detail.get('reason')
            if isinstance(reason, str):
                detail = {**detail, 'reason': detail.get('reason_label') or SKU_STATUS_REASONS.get(reason, reason)}
            if row.action == 'catalog.restored':
                text = {'archived': 'Вернул товар из архива', 'paused': 'Вернул товар с паузы'}.get(
                    detail.get('from') if isinstance(detail.get('from'), str) else None, text)
        changes_ai = row.action in (ai_global.TASK_CONFIGURED, ai_global.ENABLED, ai_global.DISABLED)
        if row.action == ai_global.TASK_CONFIGURED:
            text = 'Включил ИИ-функцию' if detail.get('enabled') else 'Выключил ИИ-функцию'
        item = {'id': row.id, 'at': row.created_at.replace(tzinfo=row.created_at.tzinfo or timezone.utc).isoformat(), 'who': name, 'person': person,
                'action': row.action, 'text': text, 'area': a, 'area_name': AREAS[a], 'facts': ai_facts(row.action, detail) if changes_ai else facts(detail)}
        if words and not all(w in (name+' '+text+' '+' '.join(item['facts'])+' '+row.action).casefold() for w in words): continue
        items.append(item)
        if len(items) >= 100: break
    more = len(items) >= 100 or scanned >= 2000
    return {'items': items, 'more': more, 'next': last.isoformat() if more and last else None, 'areas': AREAS, 'days': days}
