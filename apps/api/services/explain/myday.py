"""Reuse home KPI sources with the same current authority."""
from fastapi import HTTPException

from ...security import effective_roles, permissions
from .. import platform_core, platform_myday, platform_snapshots, tasks_v2
from .common import bad, gap, keys, link, response, take_path, term
from .contracts import ExplainRow, ExplainRows
from .finance import notes, pnl_adapter
from .reports import report_adapter


def myday_adapter(db, user, body, settings):
    platform_core.authorize(user, 'tasks.read')
    if body.metric in ('revenue', 'units', 'returns', 'average_price', 'returns_amount', 'margin'):
        return report_adapter(db, user, body, settings, sales=True, operational=True)
    if body.metric in ('net_profit', 'before_tax', 'gross_profit', 'operating_profit', 'net_revenue', 'marketplace_margin'):
        return pnl_adapter(db, user, body, settings)
    keys(body, {'role'})
    take_path(body.path, [])
    metric = body.metric
    if metric in ('task_total', 'task_overdue'):
        overdue = metric == 'task_overdue'
        data = tasks_v2.queue(db, user, view='overdue' if overdue else '', limit=50)
        source, value = 'Задачи', data['total']
        href = '/tasks?overdue=true' if overdue else '/tasks'
        label = 'Просроченные задачи' if overdue else 'Открытые задачи'
        rows = [ExplainRow(key=row['id'], label=row['title'], value=1, source=source,
                    href=link('/tasks', task=row['id'])) for row in data['items']]
    elif metric in ('content', 'reviews'):
        role = body.filters.get('role', 'marketplace_manager')
        roles = effective_roles(user)
        if role not in ('marketplace_manager', 'designer') or (role not in roles and not roles & {'head', 'admin'}):
            raise HTTPException(403, 'Рабочая роль не назначена')
        if metric == 'reviews' and (role != 'marketplace_manager' or 'reviews.read' not in permissions(user)):
            raise HTTPException(403, 'Нет доступа к отзывам')
        data = platform_snapshots.read(db, user, 'myday', {'role': role}, lambda: platform_myday.myday(db, user, role))
        if metric == 'content':
            href = link('/factory', tab='queue', source='attention', design='true' if role == 'designer' else None)
            source, label = 'Каталог карточек', 'Карточки в очереди'
            queue = data['content_queue']
            if role == 'designer':
                queue = [row for row in queue if any(
                    fragment in issue['code'] for issue in row['issues'] for fragment in ('photo', 'image', 'infographic'))]
            value = None if data['role_data_reason'] else len(queue)
            rows = []
            for row in queue[:50] if value is not None else ():
                identity = f"{row['provider']}:{row['external_id']}"
                target = link('/factory', sku=row['sku_id']) if row.get('sku_id') else href
                rows.append(ExplainRow(key=identity, label=row['name'] or identity, value=1, source=source, href=target))
        else:
            from sqlalchemy import select
            from ...workspace_models import Review
            href, source, label = '/feedback?unanswered=true', 'Отзывы площадок', 'Отзывы без ответа'
            value = data['unanswered_reviews']
            rows = [ExplainRow(key=row.id, label='Отзыв', value=1, source=source, href=link('/feedback', review=row.id))
                    for row in db.scalars(select(Review).where(Review.tenant_id == user['tenant_id'],
                    Review.status.in_(('new', 'draft', 'escalated'))).order_by(Review.id).limit(50))] if value else []
    else:
        bad()
    return response(body, label, 'шт', value, formula=[term(label, value)],
                    rows=ExplainRows(items=rows, total=value or 0, href=href), freshness=notes(source, href),
                    gaps=[gap('Источник ещё не загружен', href)] if value is None else [])
