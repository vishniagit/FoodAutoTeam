"""Match cash journal entries to placements without writing to the journal."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
import re

from fastapi import HTTPException
from sqlalchemy import func, or_, select

from ..marketing_models import (
    MarketingCreator as Creator, MarketingDismissal as Dismissal,
    MarketingExpenseLink as Link, MarketingPlacement as Placement,
)
from ..models import Audit
from ..opex_models import OpexEntry as Entry
from ..security import permissions
from .audit import log
from .cash_import import digest
from .cash_ledger import visible_query
from .marketing_links import local_day
from .operations import owned

ZERO = Decimal('0.00')
FIRST = date(2026, 1, 1)
LAST = date(2026, 12, 31)


def ad_query(db, user):
    return visible_query(db, user).where(Entry.direction == 'out', or_(Entry.category_code == 'ads',
        (Entry.category_code == '') & Entry.category.in_(('Реклама', 'реклама', 'РЕКЛАМА'))))


def normalize(value):
    value = re.sub(r'["\'«»„“”`]', ' ', value.casefold().replace('ё', 'е'))
    return ' '.join(part for part in value.split() if part != 'ип')


def shares(db, identities):
    return dict(db.execute(select(Link.opex_entry_id, func.sum(Link.amount_share)).where(
        Link.opex_entry_id.in_(identities)).group_by(Link.opex_entry_id)).all())


def expense_view(row, finance):
    return {'id': row.id, 'day': row.day, 'counterparty': row.counterparty, 'note': row.note,
            'amount': row.amount if finance else None, 'planned': row.planned,
            'journal_href': f'/finance?tab=expenses&month={row.day:%Y-%m}&expense={row.id}' if finance else None}


def placement_expenses(db, user, identities):
    allowed = ad_query(db, user).with_only_columns(Entry.id)
    query = select(Link, Entry).join(Entry, Entry.id == Link.opex_entry_id).where(
        Link.placement_id.in_(identities), Entry.id.in_(allowed)).order_by(Entry.day.desc(), Entry.id)
    result = defaultdict(list)
    for link, entry in db.execute(query):
        result[link.placement_id].append({**expense_view(entry, True), 'amount_share': link.amount_share,
                                           'matched_by': link.matched_by})
    return result


def suggestions(db, user, entries, finance, *, placement_id=None):
    tenant = user['tenant_id']
    query = select(Placement, Creator).join(Creator, Creator.id == Placement.creator_id).where(
        Placement.tenant_id == tenant, Creator.tenant_id == tenant, Placement.status != 'cancelled')
    if placement_id:
        query = query.where(Placement.id == placement_id)
    candidates = defaultdict(list)
    for placement, creator in db.execute(query):
        for name in {normalize(s) for s in [creator.name, *creator.aliases]} - {''}:
            candidates[name].append(placement)
    ids = [entry.id for entry in entries]
    linked = defaultdict(list)
    excluded = set(db.execute(select(Dismissal.opex_entry_id, Dismissal.placement_id).where(Dismissal.opex_entry_id.in_(ids))))
    for association, title in db.execute(select(Link, Placement.title).join(Placement, Placement.id == Link.placement_id)
            .where(Placement.tenant_id == tenant, Link.opex_entry_id.in_(ids))):
        linked[association.opex_entry_id].append((association, title))
        excluded.add((association.opex_entry_id, association.placement_id))
    result = []
    for entry in entries:
        remaining = entry.amount - sum((link.amount_share for link, _ in linked[entry.id]), ZERO)
        options = []
        if remaining > 0:
            for placement in candidates[normalize(entry.counterparty)]:
                distance = abs((placement.planned_on - entry.day).days)
                if placement.published_at:
                    distance = min(distance, abs((local_day(placement.published_at) - entry.day).days))
                if distance <= 14 and (entry.id, placement.id) not in excluded:
                    cost = placement.planned_cost if finance else None
                    diff = abs(entry.amount - cost) / max(cost, Decimal(1)) if cost is not None else Decimal('Infinity')
                    options.append((distance, diff, placement.id, placement.title, min(remaining, cost) if cost else remaining))
        result.append({**expense_view(entry, finance), 'remaining': remaining if finance else None,
                       'placements': [{'id': l.placement_id, 'title': title, 'amount_share': l.amount_share if finance else None}
                                      for l, title in linked[entry.id]],
                       'suggestions': [{'id': p, 'title': title, 'amount_share': amount if finance else None, 'days': days}
                                       for days, _, p, title, amount in sorted(options)[:5]]})
    return result


def search(db, user, q, since, until, limit, offset, placement_id=None):
    query = ad_query(db, user)
    if since:
        query = query.where(Entry.day >= since)
    if until:
        query = query.where(Entry.day <= until)
    if q:
        query = query.where(or_(Entry.counterparty.icontains(q, autoescape=True), Entry.note.icontains(q, autoescape=True),
                                Entry.id == q))
    rows = list(db.scalars(query.order_by(Entry.day.desc(), Entry.id).offset(offset).limit(limit + 1)))
    return {'items': suggestions(db, user, rows[:limit], 'finance.read' in permissions(user), placement_id=placement_id),
            'has_more': len(rows) > limit}


def checked(db, user, expense_id, placement_id):
    placement = owned(db, Placement, placement_id, user['tenant_id'])
    entry = db.scalar(ad_query(db, user).where(Entry.id == expense_id).with_for_update())
    if entry is None:
        raise HTTPException(404, 'Расход не найден в вашей организации')
    return entry, placement


def attach(db, user, body):
    entry, placement = checked(db, user, body.opex_entry_id, body.placement_id)
    key = (entry.id, placement.id)
    if db.get(Link, key) is not None:
        raise HTTPException(409, 'Эта строка уже привязана к размещению')
    amount = entry.amount if body.amount_share is None else body.amount_share
    if amount + shares(db, [entry.id]).get(entry.id, ZERO) > entry.amount:
        raise HTTPException(409, 'Сумма долей превышает сумму строки журнала')
    if body.matched_by == 'auto_confirmed':
        options = suggestions(db, user, [entry], True, placement_id=placement.id)[0]['suggestions']
        if not options:
            raise HTTPException(409, 'Предложение изменилось. Обновите список')
    add_link(db, user, entry.id, placement.id, amount, body.matched_by)
    log(db, user, 'marketing.expense_linked', {'id': placement.id, 'expense_id': entry.id})
    return {'ok': True}


def add_link(db, user, expense, placement, amount, matched_by):
    db.add(Link(opex_entry_id=expense, placement_id=placement, amount_share=amount,
                matched_by=matched_by, created_by=user['id']))


def detach(db, user, expense_id, placement_id):
    entry, placement = checked(db, user, expense_id, placement_id)
    row = db.get(Link, (entry.id, placement.id))
    if row is None:
        raise HTTPException(404, 'Привязка не найдена')
    db.delete(row)
    log(db, user, 'marketing.expense_unlinked', {'id': placement.id, 'expense_id': entry.id})
    return {'ok': True}


def dismiss(db, user, expense_id, placement_id):
    entry, placement = checked(db, user, expense_id, placement_id)
    if not db.get(Dismissal, (entry.id, placement.id)):
        db.add(Dismissal(opex_entry_id=entry.id, placement_id=placement.id))
        log(db, user, 'marketing.expense_suggestion_dismissed', {'id': placement.id, 'expense_id': entry.id})
    return {'ok': True}


def import_plan(db, user, *, lock=False):
    tenant = user['tenant_id']
    existing = set(db.scalars(select(Placement.source_expense_id).where(Placement.tenant_id == tenant,
                                                                    Placement.source_expense_id.is_not(None))))
    query = ad_query(db, user).where(Entry.day.between(FIRST, LAST), Entry.planned.is_(False)).order_by(Entry.day, Entry.id)
    entries = list(db.scalars(query.with_for_update() if lock else query))
    allocated = shares(db, [entry.id for entry in entries])
    creators = {c.name: c for c in db.scalars(select(Creator).where(Creator.tenant_id == tenant,
                                                                   Creator.platform == 'other'))}
    rows, skipped = [], 0
    for entry in entries:
        remaining = entry.amount - allocated.get(entry.id, ZERO)
        if entry.id in existing or remaining <= 0:
            skipped += 1
            continue
        name = entry.counterparty.strip() or 'Контрагент не указан'
        rows.append({'expense_id': entry.id, 'creator_name': name, 'day': str(entry.day),
                    'amount': str(entry.amount), 'amount_share': str(remaining), 'version': entry.version})
    missing = sorted({r['creator_name'] for r in rows} - creators.keys())
    return {'items': rows, 'creators': missing, 'skipped': skipped, 'preview_hash': digest([tenant, missing, rows])}, creators


def apply_import(db, user, supplied_hash):
    preview, creators = import_plan(db, user, lock=True)
    if supplied_hash != preview['preview_hash']:
        prior = db.scalar(select(Audit.id).where(Audit.tenant_id == user['tenant_id'],
            Audit.action == 'marketing.history_imported', Audit.detail['preview_hash'].as_string() == supplied_hash).limit(1))
        if prior:
            return {'created': 0, 'creators': 0}
        raise HTTPException(409, 'Журнал изменился. Повторите предпросмотр')
    for name in preview['creators']:
        row = Creator(tenant_id=user['tenant_id'], name=name, platform='other')
        creators[name] = row
        db.add(row)
    db.flush()
    for item in preview['items']:
        creator = creators[item['creator_name']]
        row = Placement(tenant_id=user['tenant_id'], creator_id=creator.id, title=f'Реклама · {creator.name}'[:300],
                        format='other', planned_on=date.fromisoformat(item['day']), status='published',
                        planned_cost=Decimal(item['amount']), created_by=user['id'], source_expense_id=item['expense_id'])
        db.add(row)
        db.flush()
        add_link(db, user, item['expense_id'], row.id, Decimal(item['amount_share']), 'auto_confirmed')
    if preview['items']:
        log(db, user, 'marketing.history_imported', {'preview_hash': supplied_hash, 'placements': len(preview['items']),
                                                     'creators': len(preview['creators'])})
    return {'created': len(preview['items']), 'creators': len(preview['creators'])}


def associations(db, user, identities):
    allowed = ad_query(db, user).with_only_columns(Entry.id).where(Entry.id.in_(identities))
    rows = db.execute(select(Link.opex_entry_id, Placement.id, Placement.title, Link.amount_share)
        .join(Placement, Placement.id == Link.placement_id)
        .where(Placement.tenant_id == user['tenant_id'], Link.opex_entry_id.in_(allowed))
        .order_by(Placement.title, Placement.id))
    result = defaultdict(list)
    for expense_id, placement_id, title, amount in rows:
        result[expense_id].append({'id': placement_id, 'title': title, 'amount_share': amount})
    return result
