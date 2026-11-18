"""Creator and placement lifecycle, calendar budgets, and sales markers."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import delete, select

from ..marketing_models import (
    MarketingCreator as Creator, MarketingPlacement as Placement,
    MarketingPlacementItem as Item, ShortLink,
)
from ..models import SKU
from ..security import permissions
from .audit import log
from .operations import claim, owned
from . import marketing_expenses as expenses
from . import marketing_links as links


def can_finance(user):
    return 'finance.read' in permissions(user)


def scoped(model, user):
    return select(model).where(model.tenant_id == user['tenant_id'])


def read(db, model, user, identity):
    row = db.scalar(scoped(model, user).where(model.id == identity))
    if row is None:
        raise HTTPException(404, 'Объект не найден в вашей организации')
    return row


def placement_day(row):
    return links.local_day(row.published_at) if row.published_at else row.planned_on


def placement_items(db, placement):
    return list(db.scalars(select(Item).where(Item.placement_id == placement.id).order_by(Item.sku_id)))


def save_creator(db, user, body, identity=None):
    values = body.model_dump(exclude={'version'})
    if identity is None:
        row = Creator(tenant_id=user['tenant_id'], **values)
        db.add(row)
    else:
        row = owned(db, Creator, identity, user['tenant_id'])
        claim(db, row, body.version)
        for key, value in values.items():
            setattr(row, key, value)
    db.flush()
    log(db, user, 'marketing.creator_created' if identity is None else 'marketing.creator_updated',
        {'id': row.id, 'version': row.version, 'archived': row.archived})
    return row


def archive_creator(db, user, identity, version):
    row = owned(db, Creator, identity, user['tenant_id'])
    claim(db, row, version)
    row.archived = True
    log(db, user, 'marketing.creator_archived', {'id': row.id, 'version': row.version})
    return row


def replace_items(db, user, row, items):
    ids = {i.sku_id for i in items}
    if ids != set(db.scalars(links.sku_query(user['tenant_id']).with_only_columns(SKU.id).where(SKU.id.in_(ids)))):
        raise HTTPException(404, 'Товар не найден в вашей организации')
    db.execute(delete(Item).where(Item.placement_id == row.id))
    stored = [Item(placement_id=row.id, sku_id=item.sku_id, providers=list(item.providers)) for item in items]
    db.add_all(stored)
    links.sync_placement(db, user, row, stored)


def save_placement(db, user, body, identity=None):
    values = body.model_dump(exclude={'items', 'version', 'planned_cost'})
    if 'planned_cost' in body.model_fields_set:
        if not can_finance(user):
            raise HTTPException(403, 'Для изменения стоимости нужен доступ к финансам')
        values['planned_cost'] = body.planned_cost
    creator = read(db, Creator, user, body.creator_id)
    if identity is None:
        row = Placement(tenant_id=user['tenant_id'], created_by=user['id'], **values)
        db.add(row)
    else:
        row = owned(db, Placement, identity, user['tenant_id'])
        claim(db, row, body.version)
        if creator.archived and row.creator_id != creator.id:
            raise HTTPException(422, 'Этот блогер в архиве')
        for key, value in values.items():
            setattr(row, key, value)
    if identity is None and creator.archived:
        raise HTTPException(422, 'Этот блогер в архиве')
    db.flush()
    replace_items(db, user, row, body.items)
    log(db, user, 'marketing.placement_created' if identity is None else 'marketing.placement_updated',
        {'id': row.id, 'version': row.version})
    return row


def change_placement(db, user, identity, body):
    row = owned(db, Placement, identity, user['tenant_id'])
    claim(db, row, body.version)
    if body.planned_on is not None:
        row.planned_on = body.planned_on
    if body.status is not None:
        row.status = body.status
    links.sync_placement(db, user, row, placement_items(db, row))
    log(db, user, 'marketing.placement_updated', {'id': row.id, 'version': row.version})
    return row


def change_items(db, user, identity, body):
    row = owned(db, Placement, identity, user['tenant_id'])
    claim(db, row, body.version)
    replace_items(db, user, row, body.items)
    log(db, user, 'marketing.placement_items_updated', {'id': row.id, 'version': row.version})
    return row


def list_rows(db, user, *, creator_id=None, channel=None, sku_id=None, status=None):
    query = scoped(Placement, user)
    if creator_id:
        read(db, Creator, user, creator_id)
        query = query.where(Placement.creator_id == creator_id)
    if channel:
        query = query.where(Placement.creator_id.in_(scoped(Creator, user).with_only_columns(Creator.id).where(
            Creator.platform == channel)))
    if sku_id:
        read(db, SKU, user, sku_id)
        query = query.where(Placement.id.in_(select(Item.placement_id).where(Item.sku_id == sku_id)))
    if status:
        query = query.where(Placement.status == status)
    return sorted(db.scalars(query), key=lambda row: (placement_day(row), row.id), reverse=True)


def placement_views(db, user, rows, base):
    if not rows:
        return []
    tenant = user['tenant_id']
    finance = can_finance(user)
    ids = [row.id for row in rows]
    creator_ids = {row.creator_id for row in rows}
    creators = {r.id: r for r in db.scalars(scoped(Creator, user).where(Creator.id.in_(creator_ids)))}
    stored_items = list(db.scalars(select(Item).where(Item.placement_id.in_(ids)).order_by(Item.sku_id)))
    item_skus = {item.sku_id for item in stored_items}
    skus = dict(db.execute(links.sku_query(tenant).with_only_columns(SKU.id, SKU.name).where(SKU.id.in_(item_skus))).all())
    target = links.targets(db, tenant, item_skus) if item_skus else {}
    items = defaultdict(list)
    for item in stored_items:
        items[item.placement_id].append({'sku_id': item.sku_id, 'sku_name': skus.get(item.sku_id), 'providers': item.providers,
            'missing': [{'provider': p, 'reason': links.missing_reason(p)} for p in item.providers if (item.sku_id, p) not in target]})
    mapped_links = defaultdict(list)
    short_links = list(db.scalars(links.query_links(tenant).where(ShortLink.placement_id.in_(ids)).order_by(ShortLink.code)))
    for link in links.views(db, short_links, base):
        mapped_links[link['placement_id']].append(link)
    mapped_expenses = expenses.placement_expenses(db, user, ids) if finance else {}
    result = []
    for row in rows:
        linked = mapped_expenses.get(row.id, [])
        result.append({**{key: getattr(row, key) for key in ('id', 'creator_id', 'title', 'format', 'planned_on',
                       'published_at', 'status', 'erid', 'reach', 'views', 'note', 'version')},
            'creator_name': creators[row.creator_id].name, 'channel': creators[row.creator_id].platform,
            'day': placement_day(row), 'planned_cost': row.planned_cost if finance else None,
            'paid': sum((e['amount_share'] for e in linked if not e['planned']), Decimal(0)) if linked else None,
            'items': items[row.id], 'links': mapped_links[row.id], 'expenses': linked,
            'clicks': sum(link['clicks'] for link in mapped_links[row.id]),
            'needs_review': bool(row.source_expense_id and (row.published_at is None or not items[row.id]))})
    return result


def creator_views(db, user, rows):
    placements = defaultdict(list)
    for row in db.scalars(scoped(Placement, user).where(Placement.creator_id.in_({creator.id for creator in rows}))):
        placements[row.creator_id].append(row)
    short_links = list(db.scalars(links.query_links(user['tenant_id']).where(ShortLink.placement_id.in_(
        {row.id for group in placements.values() for row in group}))))
    metrics = links.stats(db, [link.id for link in short_links], links.today())
    clicks = defaultdict(int)
    for link in short_links:
        clicks[link.placement_id] += metrics.get(link.id, {}).get('clicks', 0)
    result = []
    for row in rows:
        group = placements[row.id]
        costs = [p.planned_cost for p in group if p.planned_cost is not None and p.status != 'cancelled']
        result.append({**{key: getattr(row, key) for key in ('id', 'name', 'platform', 'url', 'audience', 'contact',
                        'note', 'aliases', 'archived', 'version')}, 'placements': len(group),
            'planned_cost': sum(costs) if can_finance(user) and costs else None,
            'clicks': sum(clicks[p.id] for p in group), 'last_day': max(map(placement_day, group), default=None)})
    return result


def calendar(db, user, start, end, month, base, **filters):
    rows = list_rows(db, user, **filters)
    budget = dict.fromkeys(('plan', 'actual', 'linked', 'unlinked'))
    if can_finance(user):
        next_month = (month + timedelta(days=32)).replace(day=1)
        costs = [r.planned_cost for r in list_rows(db, user) if month <= r.planned_on < next_month
                 and r.planned_cost is not None and r.status != 'cancelled']
        entries = list(db.scalars(expenses.ad_query(db, user).where(
            expenses.Entry.day >= month, expenses.Entry.day < next_month, expenses.Entry.planned.is_(False))))
        amounts = expenses.shares(db, [entry.id for entry in entries])
        actual = sum((entry.amount for entry in entries), Decimal(0))
        linked = sum(amounts.values(), Decimal(0))
        budget = {'plan': sum(costs) if costs else None, 'actual': actual if entries else None,
                  'linked': linked if entries else None, 'unlinked': actual - linked if entries else None}
    return {'items': placement_views(db, user, [r for r in rows if start <= placement_day(r) <= end], base),
            'budget': budget}


def markers(db, user, sku_id, since, until):
    rows = list_rows(db, user, sku_id=sku_id, status='published')
    markers = [{'placement_id': r.id, 'day': placement_day(r), 'title': r.title,
                'channel': read(db, Creator, user, r.creator_id).platform}
               for r in rows if r.published_at and since <= placement_day(r) <= until]
    query = links.query_links(user['tenant_id']).where(ShortLink.sku_id == sku_id, ShortLink.placement_id.is_not(None))
    return {'items': markers, 'days': links.daily(db, query, since, until)}
