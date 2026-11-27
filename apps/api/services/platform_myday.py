"""Role home composition. The requested layout never changes actor authority."""
from ..security import effective_roles
from datetime import timedelta
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import func, select
from ..models import now
from ..mp_action_models import MPAction
from ..workspace_models import Review
from ..marketplace_work_models import MarketplaceStream
from ..security import permissions
from . import platform_core as core, platform_sales, platform_tasks, platform_products, sales_settlement
from . import attention_v2, content_v2, platform_finance, platform_snapshots, tasks_v2
from .onec_stock import freshness


def pnl_groups(result):
    """Five P1 bars from exactly the rows contributing to before-tax profit."""
    total = next((r for r in result['totals'] if r['key'] == 'before_tax'), None)
    if not total or total['draft_amount'] is None: return []
    codes = set(total.get('row_codes', []))
    rows = [r for r in result['rows'] if r.get('contributing', True) and (not codes or r['code'] in codes)]
    if not any(r['amount'] is not None for r in rows): return []
    groups = [{'revenue'}, {'goods'}, {'marketplace', 'promotion'}, {'company', 'depreciation', 'financing'}]
    values = []
    for groupset in groups:
        selected = [r for r in rows if r['group'] in groupset]
        known = [r for r in selected if r['amount'] is not None]
        value = sum((Decimal(r['amount'])*r['sign'] for r in known), Decimal(0)) if known else None
        values.append(core.measure(value, bool(selected) and all(r['complete'] for r in selected)))
    values.append(core.measure(Decimal(total['draft_amount']), total['complete']))
    return values


def preliminary_reason(result):
    """One plain line: why the month is not final yet (V25)."""
    if result.get('status') == 'closed' and all(t.get('complete', True) for t in result.get('totals', [])):
        return None
    blockers = [b['title'] for b in result.get('blockers', []) if b.get('title')]
    if not blockers:
        return 'Месяц не закрыт: суммы могут измениться'
    first = blockers[0].rstrip('.')
    more = f' (и ещё {len(blockers) - 1})' if len(blockers) > 1 else ''
    return f'Месяц не закрыт: {first[0].lower() + first[1:]}{more}'


def live_state(db, user, role):
    from .platform_new_products import pending
    from ..warehouse_stock_models import FulfillmentDecision
    ff_pending = db.scalar(select(func.count()).select_from(FulfillmentDecision).where(
        FulfillmentDecision.tenant_id == user['tenant_id'], FulfillmentDecision.status == 'pending')) if 'procurement.read' in permissions(user) else 0
    blocks = ['tasks', 'attention']
    if role != 'designer': blocks.append('sales')
    if 'finance.read' in permissions(user): blocks.append('finance')
    if role in ('designer', 'marketplace_manager'): blocks.append('content')
    if 'mp_actions.read' in permissions(user) or 'approvals.read' in permissions(user): blocks.append('decisions')
    if role == 'marketplace_manager' and 'reviews.read' in permissions(user): blocks.append('reviews')
    counts = tasks_v2.queue(db, user, limit=1)
    grants = permissions(user)
    stock_stale = {'catalog.read', 'integrations.read'} <= grants and freshness(
        db, user['tenant_id'])['status'] in ('warning', 'overdue')
    return {'visible_blocks': blocks, 'task_counts': {'total': counts['total'], 'overdue': counts['buckets']['overdue']},
            'fulfillment_pending': ff_pending,
            'fulfillment_stock_stale': stock_stale,
            'tasks': platform_tasks.listing(db, user, scope='mine', limit=20),
            'new_products': pending(db, user) if role in ('head', 'admin') else None}


def myday(db, user, role=None):
    core.authorize(user, 'tasks.read')
    role = role or next((r for r in ('head', 'marketplace_manager', 'designer') if r in effective_roles(user)), sorted(effective_roles(user))[0])
    if role not in effective_roles(user) and not effective_roles(user) & {'head', 'admin'}:
        raise HTTPException(403, 'Рабочая роль не назначена')
    window = core.period(db=db, user=user)
    sales = platform_sales.overview(db, user, window, revenue_metric='revenue_operational')
    limits = sales_settlement.cutoffs(db, user['tenant_id'])
    from ..report_schemas import ReportPeriod
    long_window = ReportPeriod(since=window.until-timedelta(days=59), until=window.until)
    rows, _ = core.aggregate(db, user, long_window, ['day', 'provider'], metrics=['revenue_operational', 'units'])
    for row in rows: row['metrics']['revenue'] = row['metrics'].pop('revenue_operational')
    daily_totals, _ = core.aggregate(db, user, long_window, ['day'], metrics=['revenue_operational', 'units'])
    total_map = {r['dimensions']['day']: r['metrics'] for r in daily_totals}
    total_points = []
    for i in range(60):
        day = long_window.since+timedelta(days=i)
        metrics = total_map.get(str(day), {'revenue_operational': core.redact(user, core.measure()), 'units': core.measure()})
        total_points.append({'day': day, 'provider': 'all', 'provisional': day > sales_settlement.cutoff(limits),
            'metrics': {'revenue': metrics['revenue_operational'], 'units': metrics['units']}})
    last_month = (window.until.replace(day=1)-timedelta(days=1)).strftime('%Y-%m')
    mini = {'month': last_month, 'totals': [], 'reason': core.REDACTED}
    if 'finance.read' in permissions(user):
        # Reuse the actor/ACL-bound monthly projection. A cold home must not
        # recalculate P&L that the finance screen/worker has already published.
        result = platform_snapshots.read(db, user, 'pnl_month', {'month': last_month},
                                         lambda: platform_finance.monthly(db, user, last_month))
        mini = {'month': last_month, 'reason': None, 'groups': pnl_groups(result), 'preliminary_reason': preliminary_reason(result),
            'totals': [{**r, 'preliminary': not r['complete'] or result['status'] != 'closed'} for r in result['totals']]}
    decisions = []
    if 'mp_actions.write' in permissions(user) and effective_roles(user) & {'head', 'admin', 'marketplace_manager'}:
        from .mp_action_safety import display_product
        actions = db.scalars(select(MPAction).where(MPAction.tenant_id == user['tenant_id'], MPAction.status == 'draft')
                             .order_by(MPAction.created_at, MPAction.id).limit(100))
        for action in actions:
            name = (action.subject if action.kind == 'ads_campaign_pause' else
                    display_product(db, action.tenant_id, action.subject, action.payload, action.provider,
                                    action.kind, with_photo=False)['name'])
            decisions.append({'id': action.id, 'kind': 'mp_action', 'title': f'{action.kind}: {name}',
                              'status': action.status, 'version': action.version})
    if 'approvals.read' in permissions(user):
        from ..domains.approvals import approvals
        decisions.extend({'id': a['id'], 'kind': 'approval', 'title': a['title'], 'status': a['effective_status'], 'version': a['version']}
                         for a in approvals(user, db) if a['can_decide'])
    counts = attention_v2.counts(db, user, 'active')
    queue, photos, unanswered = [], [], None
    role_reason = None
    reviews_reason = 'нет данных: отзывы не загружены'
    if role in ('designer', 'marketplace_manager'):
        data = content_v2.audit(db, user)
        role_reason = 'нет данных: каталог карточек не загружен' if not data['cards'] else None
        queue = platform_products.content_queue(db, user, data)
        skus = platform_products.catalog(db, user)
        known_content = {c['sku_id'] for c in data['items']}
        counts['kinds'].append({'key': 'missing_content', 'label': 'Товары без загруженного контента',
                               'count': sum(s.id not in known_content for s in skus)})
        details, _ = platform_products.attributes(db, user, skus)
        photos = [{**{k: getattr(s, k) for k in ('id', 'code', 'name')}, 'photo_url': details[s.id].photo_url}
                  for s in skus if s.id in details and details[s.id].photo_url][:20]
        if role == 'marketplace_manager' and 'reviews.read' in permissions(user):
            loaded = db.scalar(select(Review.id).where(Review.tenant_id == user['tenant_id']).limit(1)) or db.scalar(
                select(MarketplaceStream.id).where(MarketplaceStream.tenant_id == user['tenant_id'],
                    MarketplaceStream.kind == 'reviews', MarketplaceStream.last_success_at.is_not(None)).limit(1))
            if loaded:
                unanswered = db.scalar(select(func.count()).select_from(Review).where(Review.tenant_id == user['tenant_id'],
                                          Review.status.in_(('new', 'draft', 'escalated'))))
                reviews_reason = None
    return {'role': role, 'generated_at': now(), 'sales': sales,
            'revenue_60d': [{'day': r['dimensions']['day'], 'provider': r['dimensions']['provider'], 'metrics': r['metrics'],
                             'provisional': r['dimensions']['day'] > str(sales_settlement.cutoff(limits, r['dimensions']['provider']))} for r in rows],
            'revenue_60d_total': total_points,
            'movers': platform_sales.trends(db, user, window), 'pnl': mini,
            'tasks': platform_tasks.listing(db, user, scope='mine', limit=20), 'decisions': decisions,
            'attention': counts['kinds'], 'content_queue': queue, 'photos': photos,
            'unanswered_reviews': unanswered, 'reviews_reason': reviews_reason, 'role_data_reason': role_reason,
            **live_state(db, user, role)}
