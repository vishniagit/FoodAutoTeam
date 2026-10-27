"""Bounded, source-based lifecycle checks. No purchasing or external writes."""
from datetime import timedelta
from zoneinfo import ZoneInfo
from sqlalchemy import select, func, and_, or_, update
from sqlalchemy.orm import Session
from ..models import Task, SKU, now
from ..workspace_models import PurchaseOrder, Receipt, QualityDocument, Deal, Employee, CRMActivity
from ..discovery_models import DevelopmentDossier
from ..lifecycle_models import LifecyclePolicy, LifecycleCase, B2BTrack
from ..knowledge_models import KnowledgeDocument, KnowledgeVersion
from ..order_payment_models import OrderPaymentPlan, OrderPaymentStage, OrderPaymentEvidence
from .operations import exception_task
from .task_transitions import change_status
from .sla import utc
from .audit import log
from ..security import permissions

CATALOG = {
    'development': ('Разработка задерживается', 'development.read', 'product_manager', 'Разработка', '/products/development', 'Согласовать следующий этап и новый срок', 0),
    'orders': ('Поставка просрочена', 'procurement.read', 'buyer', 'Закупки', '/supply/orders', 'Уточнить срок у поставщика и проверить план поставки', 0),
    'lots': ('Партия на карантине', 'procurement.read', 'logistician', 'Склад: карантин', '/supply/lots', 'Проверить причину карантина и решение по остатку', 0),
    'expiry': ('Срок партии истекает', 'procurement.read', 'logistician', 'Склад: сроки', '/supply/lots', 'Проверить срок и решение по остатку', 30),
    'documents': ('Документ скоро истекает', 'compliance.read', 'product_manager', 'Качество', '/products/documents', 'Запросить актуальный документ и проверить карточки', 30),
    'payments': ('Платёж требует сверки', 'finance.read', 'finance', 'Финансы', '/finance/cashflow', 'Сверить платёжный план с подтверждениями оплаты', 0),
    'crm': ('Сделка без следующего шага', 'crm.read', 'marketplace_manager', 'B2B: сделки', '/sales/clients', 'Назначить звонок или встречу и обновить срок сделки', 0),
    'b2b': ('Этап B2B просрочен', 'crm.read', 'marketplace_manager', 'B2B: этапы', '/sales/b2b', 'Записать результат этапа и следующий шаг', 0),
    'knowledge': ('Регламент требует проверки', 'team.write', 'head', 'Команда', '/team/knowledge', 'Проверить документ и выпустить новую версию', 0),
}


DELEGATED = {'documents', 'expiry'}


def defaults(): return {key: {'mode': 'observe', 'days': value[6]} for key, value in CATALOG.items() if key not in DELEGATED}


def definition(db, tenant, code, config, instant):
    today = utc(instant).astimezone(ZoneInfo('Europe/Moscow')).date()
    edge = today + timedelta(days=config['days'])
    if code == 'development':
        return DevelopmentDossier, and_(DevelopmentDossier.stage != 'launched', DevelopmentDossier.due_on < today.isoformat())
    if code == 'orders':
        return PurchaseOrder, and_(PurchaseOrder.status.in_(['approved', 'ordered', 'in_transit']), PurchaseOrder.expected_on < today)
    if code == 'lots':
        return Receipt, and_(Receipt.remaining > 0, Receipt.quarantined.is_(True))
    if code == 'expiry':
        return Receipt, and_(Receipt.remaining > 0, Receipt.expires_on <= edge)
    if code == 'documents':
        # Superseded certificates do not create tasks once a valid replacement exists.
        from sqlalchemy.orm import aliased
        newer = aliased(QualityDocument)
        replaced = select(newer.id).where(newer.tenant_id == tenant, newer.sku_id == QualityDocument.sku_id,
            newer.kind == QualityDocument.kind, newer.valid_from <= today, newer.valid_until > edge).exists()
        return QualityDocument, and_(QualityDocument.valid_until <= edge, ~replaced)
    if code == 'payments':
        # Evidence is a manual recorded payment, never an instruction to the bank.
        paid = select(func.coalesce(func.sum(OrderPaymentEvidence.payment_units), 0)).where(
            OrderPaymentEvidence.tenant_id == tenant, OrderPaymentEvidence.plan_id == OrderPaymentStage.plan_id,
            OrderPaymentEvidence.payment_stage_id == OrderPaymentStage.stage_id,
            OrderPaymentEvidence.action == 'payment').correlate(OrderPaymentStage).scalar_subquery()
        live_plan = select(OrderPaymentPlan.id).join(PurchaseOrder, and_(PurchaseOrder.id == OrderPaymentPlan.order_id,
            PurchaseOrder.tenant_id == tenant)).where(OrderPaymentPlan.tenant_id == tenant,
            OrderPaymentPlan.id == OrderPaymentStage.plan_id, OrderPaymentPlan.status == 'ready',
            OrderPaymentPlan.order_version == PurchaseOrder.version,
            PurchaseOrder.status.in_(['approved', 'in_transit', 'received'])).exists()
        return OrderPaymentStage, and_(OrderPaymentStage.due_on < today, paid < OrderPaymentStage.amount_units, live_plan)
    if code == 'crm':
        next_task = select(Task.id).join(CRMActivity, and_(CRMActivity.tenant_id == tenant, CRMActivity.task_id == Task.id)).where(
            Task.tenant_id == tenant, CRMActivity.deal_id == Deal.id, Task.source == 'crm_followup', Task.status.not_in(['done', 'cancelled'])).exists()
        return Deal, and_(Deal.stage.not_in(['won', 'lost']), Deal.expected_on < today, ~next_task)
    if code == 'b2b':
        lost = select(Deal.id).where(Deal.tenant_id == tenant, Deal.id == B2BTrack.deal_id, Deal.stage == 'lost').exists()
        return B2BTrack, and_(B2BTrack.stage != 'complete', B2BTrack.due_on < today, ~lost)
    current = select(KnowledgeDocument.id).where(KnowledgeDocument.tenant_id == tenant,
        KnowledgeDocument.current_version_id == KnowledgeVersion.id, KnowledgeDocument.archived.is_(False)).exists()
    return KnowledgeVersion, and_(KnowledgeVersion.review_on < today, current)


def item(code, row, db=None):
    name, _, role, domain, href, action, _ = CATALOG[code]
    label = getattr(row, 'title', None) or getattr(row, 'lot', None) or getattr(row, 'number', None) or getattr(row, 'label', None) or getattr(row, 'next_step', None) or row.id
    if code == 'orders' and db is not None:
        product = db.scalar(select(SKU.name).where(SKU.tenant_id == row.tenant_id, SKU.id == row.sku_id))
        label = f'Заказ {row.id[:8]} · {product or "товар не найден"}'
    due = getattr(row, 'due_on', None) or getattr(row, 'expected_on', None) or getattr(row, 'expires_on', None) or getattr(row, 'valid_until', None) or getattr(row, 'review_on', None)
    if code == 'development': href += '?dossier=' + row.id
    elif code == 'crm': href += '?deal=' + row.id
    elif code == 'b2b': href += '?track=' + row.id
    elif code == 'orders': href += '/' + row.id
    elif code in ('lots', 'expiry'): href += '?lot=' + row.id
    elif code == 'documents': href += '?doc=' + row.id
    elif code == 'knowledge': href += '?doc=' + row.document_id
    elif code == 'payments' and db is not None:
        plan = db.get(OrderPaymentPlan, row.plan_id)
        if plan and plan.tenant_id == row.tenant_id: href += '?order=' + plan.order_id
    if code in ('crm', 'b2b'):
        role = getattr(row, 'owner_role', role)
        if code == 'b2b' and db is not None:
            deal = db.scalar(select(Deal).where(Deal.tenant_id == row.tenant_id, Deal.id == row.deal_id))
            if deal: role = deal.owner_role
    return {'id': row.id, 'rule': code, 'title': name, 'label': label, 'role': role, 'domain': domain, 'href': href,
        'action': action, 'due_on': str(due) if due else None, 'basis': 'persisted_source',
        'updated_at': utc(row.updated_at).isoformat() if getattr(row, 'updated_at', None) else None}


def report(db, user, code=None, offset=0, limit=25):
    policy = db.scalar(select(LifecyclePolicy).where(LifecyclePolicy.tenant_id == user['tenant_id']))
    rules = {key: (policy.rules.get(key, value) if policy else value) for key, value in defaults().items()}
    allowed = permissions(user); instant = now(); groups = []; items = []
    for key, values in CATALOG.items():
        if values[1] not in allowed: continue
        config = rules.get(key, {'mode': 'domain', 'days': values[6]})
        model, predicate = definition(db, user['tenant_id'], key, config, instant)
        query = select(model).where(model.tenant_id == user['tenant_id'], predicate)
        count = db.scalar(select(func.count()).select_from(query.subquery()))
        groups.append({'code': key, 'title': values[3], 'check': values[0], 'count': count,
            'mode': config['mode'], 'days': config['days'], 'href': values[4],
            'source_count': db.scalar(select(func.count(model.id)).where(model.tenant_id == user['tenant_id']))})
        if code == key or code is None:
            rows = db.scalars(query.order_by(model.id).offset(offset if code else 0).limit(limit if code else 3)).all()
            items.extend(item(key, row, db) for row in rows)
    return {'as_of': instant.isoformat(), 'groups': groups, 'items': items, 'total': sum(g['count'] for g in groups),
        'page_total': next((g['count'] for g in groups if g['code'] == code), 0) if code else None,
        'policy': {'version': policy.version if policy else 0, 'rules': rules, 'last_run_at': policy.last_run_at if policy else None,
            'last_result': policy.last_result if policy else {}, 'can_configure': 'automation.write' in allowed},
        'external_writes': 0, 'scope': 'permission_scoped_local_sources'}


def permitted_actor(db, policy):
    from .access_policy_runtime import resolve
    from .access_scope_guard import bind_effective_actor
    employee = db.scalar(select(Employee).where(Employee.tenant_id == policy.tenant_id, Employee.subject == policy.creator))
    if not employee or not employee.active: return None
    roles = sorted(set(policy.actor_roles) & set(employee.roles)) if employee else policy.actor_roles
    if not roles: return None
    actor = {'id': policy.creator, 'tenant_id': policy.tenant_id, 'roles': roles}
    context = resolve(db, actor)
    if context.blocked or context.brands.mode != 'all' or context.categories.mode != 'all': return None
    actor = bind_effective_actor(actor, context)
    return actor if 'automation.write' in permissions(actor) else None


def run(db, policy, instant):
    actor = permitted_actor(db, policy)
    if not actor: return {'blocked': 'authority_revoked', 'created': 0, 'closed': 0, 'scanned': 0, 'external_writes': 0}
    rules = {key: policy.rules.get(key, value) for key, value in defaults().items()}; cursors = dict(policy.cursors); created = closed = scanned = 0
    for code, config in rules.items():
        if config['mode'] == 'disabled' or CATALOG[code][1] not in permissions(actor): continue
        model, predicate = definition(db, policy.tenant_id, code, config, instant)
        rows = db.execute(select(model, predicate.label('triggered')).where(model.tenant_id == policy.tenant_id,
            model.id > cursors.get(code, '')).order_by(model.id).limit(100)).all()
        cursors[code] = rows[-1][0].id if len(rows) == 100 else ''
        scanned += len(rows)
        if config['mode'] != 'active': continue
        for row, triggered in rows:
            case = db.scalar(select(LifecycleCase).where(LifecycleCase.tenant_id == policy.tenant_id,
                LifecycleCase.rule == code, LifecycleCase.object_id == row.id))
            if triggered:
                if case is None:
                    case = LifecycleCase(tenant_id=policy.tenant_id, rule=code, object_id=row.id, active=True, occurrence=1); db.add(case); db.flush()
                elif not case.active:
                    case.active = True; case.occurrence += 1; case.task_id = None
                if config['mode'] == 'active' and not case.task_id:
                    data = item(code, row, db)
                    if code == 'b2b':
                        deal = db.scalar(select(Deal).where(Deal.tenant_id == policy.tenant_id, Deal.id == row.deal_id))
                        if deal: data['role'] = deal.owner_role
                    source, ref = ('supply_delayed', row.id) if code == 'orders' else (None, None)
                    if code == 'payments':
                        plan = db.get(OrderPaymentPlan, row.plan_id)
                        if plan and plan.tenant_id == policy.tenant_id: source, ref = 'purchase_payment', plan.order_id
                    task = db.scalar(select(Task).where(Task.tenant_id == policy.tenant_id, Task.source == source,
                        Task.object_ref == ref, Task.status.not_in(['done', 'cancelled']))) if source else None
                    if task is None:
                        task = exception_task(db, policy.tenant_id, 'lifecycle_' + code, row.id, data['title'] + ': ' + data['label'], data['role'], days=1)
                        if code == 'crm': task.assignee_id = row.assignee_id
                        elif code == 'b2b' and deal: task.assignee_id = deal.assignee_id
                        created += 1
                    db.flush(); case.task_id = task.id
            elif case and case.active:
                case.active = False
                task = db.get(Task, case.task_id) if case.task_id else None
                if task and task.tenant_id == policy.tenant_id and task.source == 'lifecycle_' + code and task.status not in ('done', 'cancelled'):
                    change_status(db, task, task.version, 'done', mode='domain_condition', source_kind='lifecycle.resolved', at=instant); closed += 1
        # Deleted source rows cancel the old task; absence is never success.
        cases = db.scalars(select(LifecycleCase).where(LifecycleCase.tenant_id == policy.tenant_id,
            LifecycleCase.rule == code, LifecycleCase.active.is_(True),
            ~select(model.id).where(model.tenant_id == policy.tenant_id, model.id == LifecycleCase.object_id).exists()).limit(100)).all()
        for case in cases:
            case.active = False
            task = db.get(Task, case.task_id) if case.task_id else None
            if task and task.tenant_id == policy.tenant_id and task.source == 'lifecycle_' + code and task.status not in ('done', 'cancelled'):
                change_status(db, task, task.version, 'cancelled', mode='domain_condition', source_kind='lifecycle.source_removed', at=instant); closed += 1
    policy.cursors = cursors
    return {'created': created, 'closed': closed, 'scanned': scanned, 'external_writes': 0}


def tick(engine, instant=None):
    instant = instant or now(); completed = failed = 0
    with Session(engine) as db:
        ids = db.scalars(select(LifecyclePolicy.id).where(or_(LifecyclePolicy.next_run_at.is_(None), LifecyclePolicy.next_run_at <= instant)).order_by(LifecyclePolicy.id).limit(20)).all()
        for identity in ids:
            if db.get_bind().dialect.name == 'sqlite': db.execute(update(LifecyclePolicy).where(False).values(updated_at=LifecyclePolicy.updated_at))
            policy = db.scalar(select(LifecyclePolicy).where(LifecyclePolicy.id == identity).with_for_update().execution_options(populate_existing=True))
            if policy.next_run_at and utc(policy.next_run_at) > utc(instant): db.commit(); continue
            try:
                policy.last_result = run(db, policy, instant); policy.last_run_at = instant; policy.next_run_at = instant + timedelta(minutes=5)
                log(db, {'id': 'system:lifecycle', 'tenant_id': policy.tenant_id}, 'lifecycle.checked', policy.last_result)
                db.commit(); completed += 1
            except Exception as error:
                from .queue_health import error_code
                db.rollback(); failed += 1
                # A broken tenant cannot starve later tenants or leak source data.
                db.execute(update(LifecyclePolicy).where(LifecyclePolicy.id == identity).values(
                    last_result={'error': error_code(error)}, last_run_at=instant, next_run_at=instant + timedelta(minutes=5)))
                db.commit()
    return {'runs': completed, 'failed': failed}
