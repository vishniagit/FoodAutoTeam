"""A development dossier references the existing operational records."""
from ..security import effective_roles
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU, Task, now
from ..workspace_models import Supplier, Supplier as Manufacturer, Quote, PurchaseOrder, Receipt, QualityDocument, ContentCard
from ..sample_models import SupplierSample
from ..food_models import FoodSpecification
from ..security import permissions
from .operations import owned, exception_task, resolve_task, unit_economics
from .discovery import digest
from .task_transitions import change_status

STAGES = [('brief', 'Бриф'), ('manufacturer', 'Производитель'), ('samples', 'Образцы'), ('economics', 'Экономика'),
          ('approval', 'Согласование'), ('production', 'Производство'), ('receipt', 'Приёмка'), ('launched', 'Продажи')]
LABELS = dict(STAGES)


def evidence(db, row):
    supplier = owned(db, Supplier, row.supplier_id, row.tenant_id) if row.supplier_id else None
    sku = owned(db, SKU, row.sku_id, row.tenant_id) if row.sku_id else None
    samples = list(db.scalars(select(SupplierSample).where(SupplierSample.tenant_id == row.tenant_id,
        SupplierSample.sku_id == row.sku_id, SupplierSample.supplier_id == row.supplier_id))) if supplier and sku else []
    quotes = list(db.scalars(select(Quote).where(Quote.tenant_id == row.tenant_id,
        Quote.sku_id == row.sku_id, Quote.supplier_id == row.supplier_id).order_by(Quote.created_at.desc()))) if supplier and sku else []
    order = owned(db, PurchaseOrder, row.order_id, row.tenant_id) if row.order_id else None
    receipts = list(db.scalars(select(Receipt).where(Receipt.tenant_id == row.tenant_id, Receipt.order_id == row.order_id))) if order else []
    accepted = [s for s in samples if s.status == 'accepted']
    food = db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == row.tenant_id, FoodSpecification.sku_id == row.sku_id)) if sku else None
    documents = list(db.scalars(select(QualityDocument).where(QualityDocument.tenant_id == row.tenant_id, QualityDocument.sku_id == row.sku_id))) if sku else []
    cards = list(db.scalars(select(ContentCard).where(ContentCard.tenant_id == row.tenant_id, ContentCard.sku_id == row.sku_id))) if sku else []
    signature = digest({'revision': row.revision, 'supplier': (supplier.id, supplier.version, supplier.status) if supplier else None,
        'sku': (sku.id, sku.version) if sku else None, 'samples': sorted((s.id, s.version) for s in accepted),
        'quotes': [q.id for q in quotes], 'food': (food.id, food.version, food.facts_confirmed) if food else None,
        'documents': sorted((d.id, d.kind, d.number, d.valid_from.isoformat(), d.valid_until.isoformat(), d.file_ref) for d in documents),
        'content': sorted((c.id, c.version, c.status) for c in cards)})
    return supplier, sku, samples, quotes, order, receipts, accepted, signature


def economics(rows):
    values = []
    for row in rows:
        price, cost = Decimal(row['price']), Decimal(row['cost'])
        result = unit_economics(price, cost + Decimal(row['returns_unit']) + Decimal(row['tax_unit']),
            Decimal(row['fees_pct']), Decimal(row['logistics']), Decimal(row['ad_pct']))
        values.append({**row, **result, 'margin_ok': Decimal(result['margin_pct']) >= Decimal(row['min_margin_pct'])})
    return values


def blocker(db, row, facts=None, for_execution=False):
    supplier, sku, samples, quotes, order, receipts, accepted, signature = facts if facts is not None else evidence(db, row)
    if supplier and supplier.status == 'blocked': return 'Производитель заблокирован'
    if sku and sku.status == 'archived': return 'Товар в архиве'
    if row.stage == 'brief' and len(row.specification.strip()) < 10: return 'Заполните ТЗ: продукт, требования, упаковка и критерии приёмки'
    if row.stage in ('brief', 'manufacturer') and not supplier: return 'Выберите производителя'
    if row.stage == 'manufacturer' and not sku: return 'Свяжите товар из каталога или создайте его через запуск идеи'
    if row.stage == 'samples' and not accepted: return 'Нужен принятый образец выбранного производителя и товара'
    if row.stage == 'economics':
        if not quotes: return 'Добавьте коммерческое предложение выбранного производителя'
        if not row.economics: return 'Заполните экономику хотя бы одного канала'
        if any(not x['margin_ok'] for x in economics(row.economics)): return 'Маржа канала ниже установленного порога'
    if row.stage == 'approval' and (not accepted or not quotes or not row.economics): return 'Проверьте образец, КП и экономику'
    if row.stage in ('production', 'receipt') and row.decisions.get('source_hash') != signature:
        return 'Основания согласования изменились — верните досье на пересмотр'
    if row.stage in ('approval', 'production', 'receipt'):
        from .development_basis import status as basis_status
        grounds = basis_status(db, row, signature, lock=for_execution)
        if any(item['state'] != 'current' for item in grounds.values()):
            return 'Подтвердите упаковку и подписанный договор: ' + '; '.join(item['label'] + ' — ' + item['reason'] for item in grounds.values() if item['state'] != 'current')
    if row.stage == 'production':
        if row.decisions.get('source_hash') != signature: return 'Основания согласования изменились — верните досье на пересмотр'
        if any(key not in row.decisions.get('milestones', {}) for key in ('schedule', 'batch')):
            return 'Подтвердите дату производства и готовность партии'
        if not order or order.status not in ('approved', 'in_transit', 'received'): return 'Нужен согласованный заказ выбранного производителя и товара'
    if row.stage == 'receipt':
        if row.decisions.get('source_hash') != signature: return 'Основания согласования изменились — требуется пересмотр'
        if not any(r.received > r.defective and not r.quarantined and r.expires_on > now().date() for r in receipts): return 'Нужна приёмка годной партии вне карантина'
        if not sku or sku.status != 'active': return 'Утвердите товар через действующий процесс согласования'
        food = db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id == row.tenant_id, FoodSpecification.sku_id == row.sku_id))
        if not food or not food.facts_confirmed: return 'Подтвердите пищевую информацию'
        document = db.scalar(select(QualityDocument).where(QualityDocument.tenant_id == row.tenant_id, QualityDocument.sku_id == row.sku_id,
            QualityDocument.kind.in_(['declaration', 'certificate']), QualityDocument.valid_from <= now().date(), QualityDocument.valid_until >= now().date()))
        if not document: return 'Добавьте действующий документ качества'
        if any(c['channel'] in ('WB', 'Ozon') for c in row.economics):
            for channel in [c['channel'] for c in row.economics if c['channel'] in ('WB', 'Ozon')]:
                if not db.scalar(select(ContentCard).where(ContentCard.tenant_id == row.tenant_id, ContentCard.sku_id == row.sku_id,
                    ContentCard.channel == channel, ContentCard.status == 'approved')): return 'Согласуйте контент для ' + channel
    return None


def history(row, user, action, note=''):
    row.history = row.history + [{'at': now().isoformat(), 'actor': user['id'], 'action': action, 'note': note,
        'stage': row.stage, 'revision': row.revision, 'version': row.version,
        'snapshot': {'specification': row.specification, 'supplier_id': row.supplier_id, 'sku_id': row.sku_id, 'economics': row.economics,
                     'budget': str(row.budget) if row.budget is not None else None,
                     'production_basis': row.decisions.get('production_basis', {})}}]


def next_task(db, row):
    if row.stage == 'launched': return
    role = 'head' if row.stage == 'approval' else 'buyer' if row.stage in ('manufacturer', 'samples', 'production', 'receipt') else 'product_manager'
    task = exception_task(db, row.tenant_id, 'development_' + row.stage, row.id, LABELS[row.stage] + ': ' + row.title, role)
    if row.due_on: task.due_at = datetime.combine(date.fromisoformat(row.due_on), time(18), tzinfo=timezone.utc)


def invalidate(db, row, user):
    for task in db.scalars(select(Task).where(Task.tenant_id == row.tenant_id, Task.object_ref == row.id,
        Task.source.like('development_%'), Task.status.not_in(['done', 'cancelled']))):
        change_status(db, task, task.version, 'cancelled', mode='domain_condition', source_kind='development.revised')
    row.revision += 1; row.stage = 'brief'; row.decisions = {}; row.launched_on = None
    history(row, user, 'revised', 'Изменение ТЗ, товара, производителя или экономики снимает согласование')


def present(db, user, row):
    facts = evidence(db, row)
    supplier, sku, samples, quotes, order, receipts, accepted, signature = facts
    perms = permissions(user)
    result = {k: getattr(row, k) for k in ('id', 'title', 'owner', 'candidate_id', 'supplier_id', 'sku_id', 'order_id', 'stage', 'specification',
        'revision', 'decisions', 'due_on', 'history', 'launched_on', 'version')}
    result.update(supplier_name=supplier.name if supplier else None, sku_name=sku.name if sku else None,
        blocker=blocker(db, row, facts), can_advance='ideas.write' in perms and (row.stage != 'approval' or bool(effective_roles(user) & {'head', 'admin', 'product_manager'})),
        next_stage=STAGES[[s[0] for s in STAGES].index(row.stage) + 1][0] if row.stage != 'launched' else None,
        sample_count=len(samples) if 'samples.read' in perms else None, accepted_samples=len(accepted) if 'samples.read' in perms else None,
        quote_count=len(quotes) if 'suppliers.read' in perms else None,
        order_status=order.status if order and 'procurement.read' in perms else None,
        receipt_count=len(receipts) if 'procurement.read' in perms else None,
        approval_current=bool(row.decisions) and row.decisions.get('source_hash') == signature)
    if 'finance.read' in perms or 'suppliers.write' in perms:
        result.update(budget=str(row.budget) if row.budget is not None else None, economics=economics(row.economics))
    else:
        result.update(budget=None, economics=[])
        result['history'] = [{**entry, 'snapshot': {k: v for k, v in entry.get('snapshot', {}).items() if k not in ('economics', 'budget')}} for entry in row.history]
    result['outcomes'] = outcomes(db, user, row)
    from .development_basis import status as basis_status
    result['production_basis'] = basis_status(db, row, signature)
    result['context_hash'] = signature
    result['as_of'] = now().isoformat()
    return result


def outcomes(db, user, row):
    from ..committee_launch_models import LaunchPlan
    from .committee_launch_reviews import reviews
    plan = db.scalar(select(LaunchPlan).where(LaunchPlan.tenant_id == row.tenant_id, LaunchPlan.dossier_id == row.id))
    if plan:
        return {'state': 'committee_launch', 'source': 'Факты SKU по дням и отчёты',
                'launch_plan_id': plan.id, 'reviews': reviews(db, plan, 'finance.read' in permissions(user))}
    if row.stage != 'launched' or not row.launched_on or not row.sku_id or 'finance.read' not in permissions(user): return None
    from ..workspace_models import FinanceLine
    from ..domains.finance import ARTICLES
    from .data_marts import build_pnl
    lines = list(db.scalars(select(FinanceLine).where(FinanceLine.tenant_id == row.tenant_id, FinanceLine.sku_id == row.sku_id,
        FinanceLine.day >= date.fromisoformat(row.launched_on), FinanceLine.day <= now().date()).limit(5001)))
    if not lines: return {'state': 'no_data', 'revenue': None, 'profit': None, 'source': 'Загруженные финансовые строки', 'coverage_complete': False}
    if len(lines) > 5000: return {'state': 'limit', 'revenue': None, 'profit': None, 'source': 'Загруженные финансовые строки', 'coverage_complete': False}
    product = owned(db, SKU, row.sku_id, row.tenant_id)
    pnl = build_pnl(lines, {product.id: product}, ARTICLES)
    overhead = db.scalar(select(FinanceLine.id).where(FinanceLine.tenant_id == row.tenant_id, FinanceLine.sku_id.is_(None),
        FinanceLine.day >= date.fromisoformat(row.launched_on), FinanceLine.day <= now().date()).limit(1))
    return {'state': 'available', 'revenue': pnl['totals']['revenue'] if not pnl['unmatched'] else None, 'profit': pnl['totals']['profit'] if pnl['complete'] and not pnl['unmatched'] and not overhead else None,
        'source': 'Загруженные финансовые строки; покрытие периода требует сверки', 'coverage_complete': False}


def advance(db, user, row, note):
    problem = blocker(db, row, for_execution=True)
    if problem: raise HTTPException(422, problem)
    if row.stage == 'launched': raise HTTPException(409, 'Продукт уже запущен')
    if row.stage == 'approval':
        if not effective_roles(user) & {'head', 'admin', 'product_manager'}: raise HTTPException(403, 'Нужно решение руководителя или продакт-менеджера')
        row.decisions = {**row.decisions, 'revision': row.revision, 'actor': user['id'], 'at': now().isoformat(), 'note': note, 'source_hash': evidence(db, row)[-1]}
    from . import committee_launch as launch
    plan = None
    if row.stage == 'receipt':
        plan = launch.plan_for_sku(db, user, row.sku_id, 'before_sales', authorize_spend=True)
    old = row.stage
    row.stage = STAGES[[s[0] for s in STAGES].index(old) + 1][0]
    resolve_task(db, row.tenant_id, 'development_' + old, row.id)
    history(row, user, 'advanced', note)
    if row.stage == 'launched':
        if plan:
            launch.record_launch(db, user, plan, row)
            row.launched_on = plan.launched_on.isoformat()
        else:
            row.launched_on = now().date().isoformat()
        for days in (() if plan else (30, 60, 90)):
            task = exception_task(db, row.tenant_id, 'development_review_' + str(days), row.id,
                f'Оценить продукт через {days} дней: ' + row.title, 'product_manager', days=1)
            task.due_at = now() + timedelta(days=days)
    next_task(db, row)
