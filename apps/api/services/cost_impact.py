"""Read-only consequences of a dated cost edit, including frozen P&L months."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from sqlalchemy import select
from ..marketplace_work_models import MarketplaceFact as Fact
from ..pnl_models import PnlMonth
from . import calculation_center as costs, calculation_math, money_v2
from .expense_scenarios import money


def preview(db, user, sku_id, body):
    sku = costs.product(db, user, sku_id)
    rows = costs.costs_for(db, user['tenant_id'], [sku_id])
    proposed = Decimal(calculation_math.cost(body.lines)['unit_cost'])
    # The next confirmed date still supersedes a backdated correction.
    following = min((r.effective_on for r in rows if r.state == 'confirmed' and r.effective_on > body.effective_on), default=date.max)
    accounts = money_v2.accounts_of(db, user['tenant_id'])
    offers, _, _ = money_v2.catalog(db, user['tenant_id'])
    periods = defaultdict(lambda: {'units': 0, 'old_cogs': Decimal(0), 'new_cogs': Decimal(0), 'complete': True})
    from .product_cost_history import DatedCosts
    dated = DatedCosts(db, user['tenant_id'], [sku_id])
    old_cost = dated.value(sku, body.effective_on)
    for fact in db.scalars(select(Fact).where(Fact.tenant_id == user['tenant_id'], Fact.day >= body.effective_on,
            Fact.day < following, Fact.kind.in_(['finance', 'sales']))):
        account = accounts.get(fact.account_id)
        if not account: continue
        if account.provider == 'ym':
            sales = [(fact.external_sku, 0, fact.quantity or 0)] if fact.kind == 'sales' else []
        elif fact.kind == 'finance':
            sales = (money_v2.wb_operations if account.provider == 'wb' else money_v2.ozon_operations)(fact.raw or {})[2]
        else:
            continue
        for external, _, units in sales:
            offer = offers.get((account.id, external))
            if not offer or offer.sku_id != sku_id or not units: continue
            part = periods[str(fact.day)[:7]]
            factor = offer.unit_factor if offer.unit_factor and offer.confirmed_by else None
            old = dated.value(sku, fact.day, returned=units < 0)
            if factor is None or old is None or units < 0:
                part['complete'] = False
                continue
            part['units'] += units*factor
            part['old_cogs'] += old*units*factor
            part['new_cogs'] += proposed*units*factor
    closed = {str(m.month)[:7] for m in db.scalars(select(PnlMonth).where(PnlMonth.tenant_id == user['tenant_id'], PnlMonth.status == 'closed'))}
    result = {'sku_id': sku_id, 'expected_version': max((r.version for r in rows), default=0),
        'old_cost': money(old_cost) if old_cost is not None else None, 'new_cost': money(proposed),
        'effective_on': str(body.effective_on), 'until': str(following) if following != date.max else None,
        'state': body.state, 'periods': [{'month': month, 'units': part['units'], 'complete': part['complete'],
            'cogs_before': money(part['old_cogs']) if part['complete'] else None,
            'cogs_after': money(part['new_cogs']) if part['complete'] else None,
            'profit_delta': money(part['old_cogs']-part['new_cogs']) if part['complete'] and body.state == 'confirmed' else None,
            'closed': month in closed, 'requires_correction': month in closed,
            'href': '/finance/pnl/readiness?month='+month} for month, part in sorted(periods.items())],
        'note': 'Закрытые месяцы сохраняют зафиксированные суммы; для их изменения используйте корректировку P&L. Плановая стоимость не меняет факт.'}
    result['preview_hash'] = costs.digest({'result': result, 'input': body.model_dump(mode='json', exclude={'impact_hash'})})
    return result
