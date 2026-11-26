"""V25: ad spend of the week for «Мой день» — marketplace ads plus the journal's «Реклама» payments.

Read-only. The week is the last 7 days that have loaded sales facts (the same anchor as the other
«Мой день» tiles), compared with the 7 days before. WB comes from the ads statistics facts, Ozon and
Яндекс Маркет from their finance charges (U22), bloggers and other channels from the expense journal.
"""
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select

from . import calc_settings
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact
from ..opex_models import OpexEntry as Entry
from ..security import permissions
from . import platform_core as core
from .marketing_expenses import ad_query

CENT = Decimal('.01')
LABELS = {'wb': 'Реклама WB', 'ozon': 'Реклама Ozon', 'ym': 'Продвижение Я.Маркета', 'journal': 'Оплаты «Реклама» в журнале'}
NOTES = {'wb': 'статистика кампаний WB', 'ozon': 'финансовые начисления Ozon', 'ym': 'финансовый отчёт Я.Маркета',
         'journal': 'журнал расходов, статья «Реклама»'}


def money(value):
    return None if value is None else str(Decimal(value).quantize(CENT))


def _wb(db, tenant, since, until):
    accounts = select(Account.id).where(Account.tenant_id == tenant, Account.provider == 'wb')
    loaded = db.scalar(select(func.count()).select_from(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'ads',
                                                                    Fact.account_id.in_(accounts)))
    if not loaded:
        return None
    return db.scalar(select(func.coalesce(func.sum(Fact.amount), 0)).where(
        Fact.tenant_id == tenant, Fact.kind == 'ads', Fact.account_id.in_(accounts), Fact.day >= since, Fact.day <= until))


def _charges(db, user, window):
    rows, total = core.aggregate(db, user, window, ['provider'], metrics=['ads', 'revenue_operational'])
    ads = {r['dimensions'].get('provider'): r['metrics']['ads'].get('value') for r in rows}
    return ads, total['revenue_operational'].get('value')


def _journal(db, user, since, until):
    query = ad_query(db, user).where(Entry.day >= since, Entry.day <= until, Entry.planned.is_(False))
    return db.scalar(query.with_only_columns(func.coalesce(func.sum(Entry.amount), 0)).order_by(None))


def _period(db, user, window):
    tenant = user['tenant_id']
    ads, revenue = _charges(db, user, window)
    wb = _wb(db, tenant, window.since, window.until)
    # Charges may be stored with a cost sign; the block shows spend as a positive amount.
    values = {'wb': abs(Decimal(wb)) if wb is not None else None,
              'ozon': abs(Decimal(ads['ozon'])) if ads.get('ozon') is not None else None,
              'ym': abs(Decimal(ads['ym'])) if ads.get('ym') is not None else None,
              'journal': abs(Decimal(_journal(db, user, window.since, window.until) or 0))}
    return values, Decimal(revenue) if revenue is not None else None


def spend(db, user, placements=0):
    small = calc_settings.get(db, user['tenant_id'], 'channels.marketing_small_base')
    """Week spend by source, the change to the previous week and ДРР; None amounts without finance access."""
    from ..report_schemas import ReportPeriod
    window = core.period('7d', db, user)
    previous = ReportPeriod(since=window.since - timedelta(days=7), until=window.since - timedelta(days=1))
    base = {'since': window.since, 'until': window.until, 'previous_since': previous.since, 'previous_until': previous.until,
            'placements': placements}
    if 'finance.read' not in permissions(user):
        return {**base, 'total': None, 'previous_total': None, 'change_pct': None, 'revenue': None, 'drr': None, 'sources': [],
                'reason': 'Нет доступа к суммам: расходы на рекламу видят роли с доступом к финансам'}
    current, revenue = _period(db, user, window)
    before, _ = _period(db, user, previous)
    total = sum((v for v in current.values() if v is not None), Decimal(0))
    previous_total = sum((v for v in before.values() if v is not None), Decimal(0))
    change = ((total - previous_total) * 100 / previous_total).quantize(Decimal('.1')) if previous_total else None
    drr = (total * 100 / revenue).quantize(Decimal('.1')) if revenue is not None and revenue >= small and total else None
    sources = []
    for key in ('wb', 'ozon', 'ym', 'journal'):
        value, old = current[key], before[key]
        if value is None and key != 'journal':
            reason = 'статистика рекламы WB не загружена' if key == 'wb' else 'нет загруженных начислений за неделю'
            sources.append({'key': key, 'label': LABELS[key], 'amount': None, 'previous': None, 'note': NOTES[key], 'reason': reason})
            continue
        sources.append({'key': key, 'label': LABELS[key], 'amount': money(value), 'previous': money(old) if old is not None else None,
                        'note': NOTES[key], 'reason': None})
    empty = not total and not previous_total
    return {**base, 'total': money(total), 'previous_total': money(previous_total), 'change_pct': str(change) if change is not None else None,
            'revenue': money(revenue), 'drr': str(drr) if drr is not None else None, 'sources': sources,
            'reason': 'За неделю нет расходов на рекламу: ни в кабинетах площадок, ни в журнале расходов' if empty else None}
