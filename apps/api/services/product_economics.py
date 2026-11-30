"""Offer economics and monthly, append-only scenarios on the common finance ledger.

All quantities here are marketplace offer units; registered SKU costs are
converted with the confirmed offer factor. A scenario never posts facts.
"""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID, uuid5, NAMESPACE_URL

from fastapi import HTTPException
from pydantic import Field, model_validator
from sqlalchemy import select

from ..calculation_models import CalculationRecord as Record
from ..calculation_schemas import ExactInput
from ..marketplace_work_models import MarketplaceFact as Fact, MarketplaceJob as Job
from ..pnl_schemas import PnlSettings
from . import calculation_center as costs, money_v2, pnl
from .expense_scenarios import money
from .audit import log
from .product_cost_history import legacy_before
from .unit_math import contribution, marketplace_expenses

KIND = 'product_economics_scenario'
ZERO = Decimal(0)
GENERAL = {'shared_marketplace', 'company_opex', 'fulfillment', 'delivery', 'writeoffs', 'depreciation', 'interest', 'taxes', 'vat_adjustment', 'advertising'}


class ExpenseBasis(ExactInput):
    percent: Decimal = Field(ge=0, le=100, decimal_places=6, max_digits=10)
    per_unit: Decimal = Field(ge=0, le=1000000000, decimal_places=6, max_digits=18)
    source_ref: str = Field(min_length=3, max_length=1000)


class Condition(ExactInput):
    effective_on: date
    price: Decimal | None = Field(None, gt=0, le=1000000000, decimal_places=6, max_digits=18)
    unit_cost: Decimal | None = Field(None, ge=0, le=1000000000, decimal_places=6, max_digits=18)
    expenses: ExpenseBasis | None = None


class DayQuantity(ExactInput):
    day: date
    units: int = Field(ge=0, le=10000000, strict=True)


class OfferPlan(ExactInput):
    offer_id: str = Field(min_length=1, max_length=64)
    units: int = Field(ge=0, le=10000000, strict=True)
    distribution: list[DayQuantity] = Field(default_factory=list, max_length=31)
    conditions: list[Condition] = Field(default_factory=list, max_length=31)


class GeneralExpense(ExactInput):
    code: str = Field(max_length=60)
    amount: Decimal = Field(ge=0, le=1000000000, decimal_places=2, max_digits=18)
    note: str = Field(min_length=3, max_length=1000)


class Adjustment(ExactInput):
    code: str = Field(max_length=60)
    amount: Decimal = Field(ge=-1000000000, le=1000000000, decimal_places=2, max_digits=18)
    note: str = Field(min_length=3, max_length=1000)


class ScenarioInput(ExactInput):
    month: str = Field(pattern=r'^(20\d{2}|2100)-(0[1-9]|1[0-2])$')
    name: str = Field(min_length=1, max_length=200)
    items: list[OfferPlan] = Field(min_length=1, max_length=500)
    general_expenses: list[GeneralExpense] = Field(default_factory=list, max_length=20)
    adjustments: list[Adjustment] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def scope(self):
        start, end = pnl.month_dates(self.month)
        if len({i.offer_id for i in self.items}) != len(self.items):
            raise ValueError('Предложение повторяется в сценарии')
        for item in self.items:
            if item.distribution and (sum(d.units for d in item.distribution) != item.units or len({d.day for d in item.distribution}) != len(item.distribution)):
                raise ValueError('Распределение по дням должно совпадать с планом количества')
            if len({c.effective_on for c in item.conditions}) != len(item.conditions):
                raise ValueError('Условия на одну дату повторяются')
            if any(not start <= d.day <= end for d in item.distribution) or any(not start <= c.effective_on <= end for c in item.conditions):
                raise ValueError('Дата условий или количества вне месяца')
        if len({e.code for e in self.general_expenses}) != len(self.general_expenses) or any(e.code not in GENERAL for e in self.general_expenses):
            raise ValueError('Проверьте статьи общих расходов и повторы')
        codes = {d[0] for d in pnl.DEFINITIONS}
        if len({a.code for a in self.adjustments}) != len(self.adjustments) or any(a.code not in codes for a in self.adjustments):
            raise ValueError('Проверьте статьи ручных поправок и повторы')
        return self


class ScenarioSave(ExactInput):
    inputs: ScenarioInput
    scenario_id: UUID | None = None
    expected_revision_id: str | None = Field(None, max_length=64)
    copied_from: str | None = Field(None, max_length=64)
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: UUID


def access(user, write=False):
    costs.allowed(user, 'finance.write' if write else 'finance.read')
    costs.whole_workspace(user)


def number(value):
    return Decimal(str(value)) if value is not None else None


def serial_money(value):
    return money(value) if value is not None else None


def sources(db, user, month, *, sku_id=None):
    access(user)
    start, end = pnl.month_dates(month)
    tenant = user['tenant_id']
    today = costs.business_today(db, tenant)
    accounts = money_v2.accounts_of(db, tenant)
    offers, skus, _ = money_v2.catalog(db, tenant)
    if sku_id is not None:
        # The product screen only presents current unit economics. It still
        # uses provider-wide coverage and the same historical rate basis.
        offers = {key: offer for key, offer in offers.items() if offer.sku_id == sku_id}
        accounts = {key: account for key, account in accounts.items()
                    if any(offer.account_id == key for offer in offers.values())}
        skus = {key: sku for key, sku in skus.items() if key == sku_id}
    else:
        book = pnl.owned(db, tenant, start)
        settings = PnlSettings(**(book.settings if book else {})).model_dump(mode='json')
    versions = costs.costs_for(db, tenant, skus)
    by_sku = defaultdict(list)
    for version in versions:
        by_sku[version.sku_id].append(version)
    # Each account has its own last 28 completely covered finance days.
    windows, history, finance_evidence = {}, {}, {}
    for account in accounts.values():
        if sku_id is not None and account.provider == 'ym':
            continue  # YM has no known payout, so its expense basis is always incomplete.
        from .marketplace_work import coverage
        jobs = list(db.scalars(select(Job).where(Job.tenant_id == tenant, Job.account_id == account.id,
            Job.kind == 'finance', Job.status == 'done', Job.since < today)))
        ends = sorted({min(j.until, today-timedelta(days=1)) for j in jobs}, reverse=True)
        until = next((d for d in ends if coverage(jobs, d-timedelta(days=27), d)), ends[0] if ends else today-timedelta(days=1))
        since = until-timedelta(days=27)
        windows[account.id] = (since, until)
        key = (since, until, account.provider)
        if key not in history:
            history[key] = money_v2.finance(db, user, since, until, provider=account.provider, by_offer=True)
        if sku_id is None:
            refs = list(db.execute(select(Fact.id, Fact.revision, Fact.payload_hash, Fact.job_id).where(
                Fact.tenant_id == tenant, Fact.account_id == account.id, Fact.kind == 'finance', Fact.day >= since, Fact.day <= until).order_by(Fact.id)))
            finance_evidence[account.id] = {'hash': costs.digest([list(r) for r in refs]), 'jobs': sorted({r.job_id for r in refs})}
    if sku_id is None:
        actual = money_v2.finance(db, user, start, end, by_offer=True)
        actual_items = {r['offer_id']: r for r in actual['products'] if r.get('offer_id')}
        actual_providers = {row['account_id']: row for row in reversed(actual['providers'])}
    history_items, history_providers = {}, {}
    for key, report in history.items():
        items_by_offer, providers_by_account = {}, {}
        for row in report['products']:
            items_by_offer.setdefault(row.get('offer_id'), row)
        for row in report['providers']:
            providers_by_account.setdefault(row['account_id'], row)
        history_items[key], history_providers[key] = items_by_offer, providers_by_account
    prices = {}
    query = select(Fact).where(Fact.tenant_id == tenant, Fact.kind == 'prices')
    if sku_id is not None:
        from .marketplace_analytics_data import offer_pairs
        query = query.where(offer_pairs(Fact.account_id, Fact.external_sku, offers))
    for fact in db.scalars(query.order_by(Fact.day, Fact.updated_at, Fact.id)):
        prices[fact.account_id, fact.external_sku] = fact
    items = []
    for (account_id, external), offer in offers.items():
        account, sku = accounts.get(account_id), skus.get(offer.sku_id)
        if not account or not sku:
            continue
        window = windows.get(account_id)
        history_key = (*window, account.provider) if window else None
        report = history.get(history_key)
        hist = history_items.get(history_key, {}).get(offer.id)
        provider = history_providers.get(history_key, {}).get(account_id)
        ads_source = report['total']['ads_source'] if report is not None else None
        factor = offer.unit_factor if offer.unit_factor and offer.unit_factor > 0 and offer.confirmed_by else None
        cost_rows = by_sku[sku.id]
        current_cost = costs.dated_cost(cost_rows, today)
        base_cost = current_cost.unit_cost if current_cost else (sku.cost if not any(v.state == 'confirmed' for v in cost_rows) and sku.cost > 0 else legacy_before(cost_rows))
        fact = prices.get((account_id, external))
        price = fact.amount if fact else None
        # WB size prices must be identical; otherwise the offer needs a finer identity.
        ambiguous = bool(fact and account.provider == 'wb' and len({str(s.get('discountedPrice', s.get('price'))) for s in (fact.raw or {}).get('sizes', [])}) > 1)
        fresh = bool(fact and today-timedelta(days=2) <= fact.day <= today and price is not None and price > 0 and not ambiguous)
        finance_complete = bool(hist and provider and provider['complete'] and not provider['estimate'] and not provider['unknown'] and hist['fees_complete'] and hist['payout_known'] and hist['unit_basis_known'] and factor and hist['units'] > 0 and Decimal(hist['revenue']) > 0)
        complete = finance_complete and ads_source != 'unresolved'
        expense_groups = dict(hist.get('expense_groups', {})) if hist else {}
        if ads_source == 'bank': expense_groups.pop('ads', None)
        pct = sum((number(v) for k, v in expense_groups.items() if k in {'commission', 'acquiring', 'ads'}), ZERO)*100/Decimal(hist['revenue']) if complete else None
        fixed = sum((number(v) for k, v in expense_groups.items() if k not in {'commission', 'acquiring', 'ads'}), ZERO)*factor/hist['units'] if complete else None
        offer_cost = base_cost*factor if base_cost is not None and factor else None
        expenses = marketplace_expenses(price, pct, fixed) if fresh and complete else None
        profit, margin = contribution(price, offer_cost, expenses) if expenses is not None and offer_cost is not None else (None, None)
        if sku_id is not None:
            items.append({'offer_id': offer.id, 'sku_id': sku.id, 'provider': account.provider,
                'price': serial_money(price), 'price_fresh': fresh, 'unit_cost': serial_money(offer_cost),
                'expenses': serial_money(expenses), 'profit': serial_money(profit), 'margin': serial_money(margin),
                'history': {'complete': complete}})
            continue
        since, until = window
        actions = []
        if offer_cost is None: actions.append({'label': 'Указать себестоимость', 'href': '/finance/calculations/costs?sku='+sku.id})
        if factor is None or ambiguous: actions.append({'label': 'Проверить комплектацию', 'href': '/tools/marketplace-offers'})
        if not finance_complete: actions.append({'label': 'Загрузить отчёт', 'href': '/finance/wb' if account.provider == 'wb' else '/tools/marketplace-sources'})
        if ads_source == 'unresolved': actions.append({'label': 'Выбрать источник рекламы', 'href': '/finance'})
        if not fresh: actions.append({'label': 'Обновить цену', 'href': '/settings/integrations'})
        actual_row = actual_items.get(offer.id)
        actual_provider = actual_providers.get(account_id)
        actual_complete = bool(actual_row and actual_provider and actual_provider['complete'] and not actual_provider['estimate'] and not actual_provider['unknown'] and actual_row['fees_complete'] and actual_row['payout_known'] and factor)
        unit_count = Decimal(hist['units'])/factor if complete else None
        source = {'offer_version': offer.version, 'sku_version': sku.version, 'factor': factor,
            'price_id': fact.id if fact else None, 'price_revision': fact.revision if fact else None, 'price_hash': fact.payload_hash if fact else None,
            'price_day': str(fact.day) if fact else None, 'price': str(price) if price is not None else None,
            'cost_versions': [costs.cost_dict(v) for v in cost_rows], 'legacy_cost': str(sku.cost),
            'legacy_before': str(legacy_before(cost_rows)) if legacy_before(cost_rows) is not None else None,
            'finance_since': str(since), 'finance_until': str(until), 'finance': hist, 'complete': complete,
            'fresh': fresh, 'ads_source': ads_source, 'settings': settings,
            'finance_source_hash': finance_evidence[account_id]['hash'], 'finance_job_ids': finance_evidence[account_id]['jobs']}
        items.append({'offer_id': offer.id, 'sku_id': sku.id, 'code': sku.code, 'name': sku.name,
            'account_id': account_id, 'account': account.label, 'provider': account.provider, 'external_sku': external,
            'factor': factor, 'price': serial_money(price), 'price_loaded_at': str(fact.updated_at) if fact else None,
            'price_day': str(fact.day) if fact else None, 'price_fresh': fresh,
            'unit_cost': serial_money(offer_cost), 'cost_effective_on': str(current_cost.effective_on) if current_cost else None,
            'cost_version': current_cost.version if current_cost else None, 'cost_expected_version': max((v.version for v in cost_rows), default=0),
            'cost_unit': current_cost.unit if current_cost else 'ед. каталога',
            'expenses': serial_money(expenses), 'profit': serial_money(profit),
            'margin': serial_money(margin),
            'expense_percent': str(pct) if pct is not None else None, 'expense_fixed': str(fixed) if fixed is not None else None,
            'ads_percent': str(number(expense_groups.get('ads', '0'))*100/Decimal(hist['revenue'])) if complete else None,
            'history': {'since': str(since), 'until': str(until), 'complete': complete, 'units': str(unit_count) if unit_count is not None else None,
                'average_sale_price': serial_money(Decimal(hist['revenue'])/unit_count) if unit_count else None},
            'actual': {'units': str(Decimal(actual_row['units'])/factor) if actual_row and actual_row['units'] is not None and factor else None,
                'units_basis': 'marketplace_offer_units',
                'revenue': actual_row['revenue'] if actual_row else None,
                'expense_groups': dict(actual_row.get('expense_groups', {})) if actual_complete else {},
                'profit': serial_money(number(actual_row['profit'])) if actual_complete else None, 'complete': actual_complete},
            'actions': actions, 'source': source, 'source_hash': costs.digest(source)})
    if sku_id is not None:
        return {'items': items}
    represented={i['offer_id'] for i in items}
    unlinked=[r for r in actual['products'] if not r.get('shared') and r.get('offer_id') not in represented]
    unlinked_by_provider={}
    for provider in ('wb','ozon','ym'):
        selected=[r for r in unlinked if r.get('account_id') in accounts and accounts[r['account_id']].provider==provider]
        unlinked_by_provider[provider]={'count':len(selected),'revenue':serial_money(sum((number(r['revenue']) or ZERO for r in selected),ZERO)) if selected else None}
    return {'unlinked':{'name':'Непривязанные офферы','count':len(unlinked),
        'revenue':serial_money(sum((number(r['revenue']) or ZERO for r in unlinked),ZERO)) if unlinked else None,
        'items':unlinked,'by_provider':unlinked_by_provider},'month': month, 'as_of': str(today), 'items': items, 'settings': settings,
        'shared': [r for r in actual['products'] if r.get('shared')],
        'source_hash': costs.digest([{'offer_id': i['offer_id'], 'hash': i['source_hash']} for i in sorted(items, key=lambda i:i['offer_id'])])}


def daily_quantities(item, start, end):
    if item.distribution:
        return {d.day: d.units for d in item.distribution}
    days = (end-start).days+1
    each, remainder = divmod(item.units, days)
    return {start+timedelta(days=i): each+(i < remainder) for i in range(days)}


def cost_on(source, day):
    rows = [v for v in source['source']['cost_versions'] if v['effective_on'] <= str(day)]
    chosen = max(rows, key=lambda v:(v['effective_on'], v['version']), default=None)
    if chosen:
        return Decimal(chosen['unit_cost'])*source['factor'] if source['factor'] else None
    confirmed = [v for v in source['source']['cost_versions'] if v['state'] == 'confirmed']
    fallback = number(source['source']['legacy_cost']) if not confirmed else number(source['source']['legacy_before'])
    return fallback*source['factor'] if source['factor'] and fallback is not None and fallback > 0 else None


def estimate(source, price, cost, override=None):
    if not source['factor'] or price is None or cost is None:
        return None
    if override:
        pct, fixed, ads = override.percent, override.per_unit, ZERO
    elif source['expense_percent'] is not None:
        pct, fixed, ads = number(source['expense_percent']), number(source['expense_fixed']), number(source['ads_percent'])
    else:
        return None
    expenses = marketplace_expenses(price, pct, fixed)
    profit, _ = contribution(price, cost, expenses)
    return {'price': price, 'unit_cost': cost, 'expenses': expenses, 'profit': profit,
        'advertising': price*ads/100, 'marketplace_costs': expenses-price*ads/100}


def preview(db, user, body):
    source = sources(db, user, body.month)
    lookup = {s['offer_id']: s for s in source['items']}
    start, end = pnl.month_dates(body.month)
    items, selected_sources = [], []
    for item in body.items:
        current = lookup.get(item.offer_id)
        if current is None: raise HTTPException(404, 'Предложение не найдено или не сопоставлено с товаром')
        selected_sources.append({'offer_id': item.offer_id, 'source': current['source']})
        price = number(current['price']) if current['price_fresh'] else None
        unit_cost, expense_basis = None, None
        days = []
        conditions = {c.effective_on: c for c in item.conditions}
        distribution = daily_quantities(item, start, end)
        for n in range((end-start).days+1):
            day = start+timedelta(days=n)
            condition = conditions.get(day)
            if condition:
                if condition.price is not None: price = condition.price
                if condition.unit_cost is not None: unit_cost = condition.unit_cost
                if condition.expenses is not None: expense_basis = condition.expenses
            value = estimate(current, price, unit_cost if unit_cost is not None else cost_on(current, day), expense_basis)
            quantity = distribution.get(day, 0)
            days.append({'day': str(day), 'units': quantity, 'complete': value is not None,
                **{key: serial_money(v) for key, v in (value or {}).items()},
                'totals': {key: str(value[key]*quantity) if value else ('0' if quantity == 0 else None) for key in ('price', 'unit_cost', 'expenses', 'profit', 'advertising', 'marketplace_costs')}})
        totals = {key: serial_money(sum((number(d['totals'][key]) for d in days), ZERO)) if all(d['totals'][key] is not None for d in days) else None for key in ('price', 'unit_cost', 'expenses', 'profit', 'advertising', 'marketplace_costs')}
        if all(totals[k] is not None for k in ('price', 'unit_cost', 'expenses')):
            totals['profit'] = money(number(totals['price'])-number(totals['unit_cost'])-number(totals['expenses']))
        if totals['expenses'] is not None and totals['advertising'] is not None:
            totals['marketplace_costs'] = money(number(totals['expenses'])-number(totals['advertising']))
        average = {key: serial_money(number(value)/item.units) if value is not None and item.units else None for key, value in totals.items()}
        baseline = estimate(current, number(current['price']) if current['price_fresh'] else None, number(current['unit_cost']))
        drivers = None
        if baseline and all(average[k] is not None for k in ('price', 'unit_cost', 'expenses', 'profit')):
            exact_average = {k: number(totals[k])/item.units for k in ('price', 'unit_cost', 'expenses', 'profit')}
            reference_units = number(current['history']['units']) * Decimal((end-start).days+1)/28 if current['history']['units'] is not None else ZERO
            drivers = {'price': serial_money((exact_average['price']-baseline['price'])*item.units),
                'cost': serial_money((baseline['unit_cost']-exact_average['unit_cost'])*item.units),
                'expenses': serial_money((baseline['expenses']-exact_average['expenses'])*item.units),
                'quantity': serial_money((Decimal(item.units)-reference_units)*baseline['profit']),
                'reference_units': str(reference_units),
                'per_unit': serial_money(exact_average['profit']-baseline['profit']),
                'month': serial_money(number(totals['profit'])-baseline['profit']*reference_units)}
        items.append({'offer_id': item.offer_id, 'sku_id': current['sku_id'], 'name': current['name'], 'account': current['account'],
            'provider': current['provider'], 'external_sku': current['external_sku'], 'units': item.units,
            'now': {k: current[k] for k in ('price', 'unit_cost', 'expenses', 'profit')}, 'plan': average,
            'totals': totals, 'days': days, 'drivers': drivers, 'complete': totals['profit'] is not None,
            'actions': current['actions'], 'expense_basis': 'Оценка по указанному основанию' if any(c.expenses for c in item.conditions) else 'Оценка по последним 28 загруженным дням'})
    result = {'inputs': body.model_dump(mode='json'), 'sources': selected_sources, 'items': items,
        'source_hash': costs.digest(selected_sources), 'algorithm': 'offer-month-v1'}
    result['pnl'] = plan_rows(body, items)
    settings = source['settings']
    tax_known = bool(settings['tax_regime'] and settings['vat_status'] != 'unknown' and (not settings['tax_effective_from'] or settings['tax_effective_from'] <= str(start)))
    if not tax_known:
        for row in result['pnl']['rows']:
            if row['code'] in {'taxes', 'vat_adjustment'}: row['calculated'] = row['plan'] = None
        result['pnl']['complete'] = False
        for total in result['pnl']['totals']:
            if total['key'] == 'net_profit':
                total['plan'] = None; total['complete'] = False
                total['known'] = money(sum((number(r['plan'])*r['sign'] for r in result['pnl']['rows'] if r['plan'] is not None), ZERO))
    result['pnl']['tax_settings_confirmed'] = tax_known
    result['preview_hash'] = costs.digest(result)
    return result


def plan_rows(body, items):
    def sum_items(key):
        values = [i['totals'][key] for i in items]
        return sum((number(v) for v in values), ZERO) if all(v is not None for v in values) else None
    general = {e.code: e for e in body.general_expenses}
    adjustment = {a.code: a for a in body.adjustments}
    calculated = {'sales': sum_items('price'), 'cogs': sum_items('unit_cost'), 'marketplace_costs': sum_items('marketplace_costs'),
        'advertising': sum_items('advertising'), 'returns': ZERO, 'other_income': ZERO, 'compensation': ZERO}
    for code in ('marketplace_costs', 'advertising'):
        extra = general.get('shared_marketplace' if code == 'marketplace_costs' else code)
        calculated[code] = calculated[code]+extra.amount if calculated[code] is not None and extra else None
    rows = []
    for code, label, group, sign in pnl.DEFINITIONS:
        value = calculated.get(code, general[code].amount if code in general else None)
        patch = adjustment.get(code)
        plan = value+(patch.amount if patch else ZERO) if value is not None else None
        rows.append({'code': code, 'label': label, 'group': group, 'sign': sign, 'calculated': serial_money(value),
            'adjustment': serial_money(patch.amount if patch else ZERO), 'note': patch.note if patch else '',
            'general_note': general[code].note if code in general else '', 'plan': serial_money(plan),
            'offer_ids': [i['offer_id'] for i in items] if code in calculated else []})
    totals = []
    for key, label, groups in pnl.STAGES:
        selected = [r for r in rows if r['group'] in groups]
        complete = all(r['plan'] is not None for r in selected)
        known = sum((number(r['plan'])*r['sign'] for r in selected if r['plan'] is not None), ZERO)
        totals.append({'key': key, 'label': label, 'plan': serial_money(known) if complete else None, 'known': money(known), 'complete': complete})
    return {'rows': rows, 'totals': totals, 'complete': all(r['plan'] is not None for r in rows),
        'unallocated': {'marketplace': serial_money(general['shared_marketplace'].amount) if 'shared_marketplace' in general else None}}


def revision(db, user, identity):
    access(user)
    row = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.id == identity, Record.kind == KIND))
    if row is None: raise HTTPException(404, 'Ревизия сценария не найдена')
    if costs.digest(row.snapshot) != row.fingerprint: raise HTTPException(409, 'Целостность сценария нарушена')
    return row


def latest(db, tenant, scenario_id):
    return db.scalar(select(Record).where(Record.tenant_id == tenant, Record.kind == KIND,
        Record.snapshot['scenario_id'].as_string() == str(scenario_id)).order_by(Record.snapshot['revision'].as_integer().desc()).limit(1))


def save(db, user, body):
    access(user, True)
    request_hash = costs.digest(body.model_dump(mode='json'))
    receipt = db.scalar(select(Record).where(Record.tenant_id == user['tenant_id'], Record.kind == KIND,
        Record.snapshot['command_key'].as_string() == str(body.request_key)))
    if receipt:
        if receipt.request_hash != request_hash: raise HTTPException(409, 'Ключ запроса уже использован')
        return {'id': receipt.id, 'snapshot': receipt.snapshot, 'unchanged': True}
    scenario_id = str(body.scenario_id or body.request_key)
    current = latest(db, user['tenant_id'], scenario_id)
    if (current.id if current else None) != body.expected_revision_id or body.scenario_id and not current:
        raise HTTPException(409, 'Сценарий изменился. Ваш ввод сохранён; загрузите актуальную ревизию для сравнения')
    if current and current.snapshot['inputs']['month'] != body.inputs.month:
        raise HTTPException(422, 'Месяц сохранённого сценария не меняется; создайте новый сценарий')
    if body.copied_from and revision(db, user, body.copied_from).snapshot['inputs']['month'] != body.inputs.month:
        raise HTTPException(422, 'Для копирования и сравнения выберите сценарий того же месяца')
    result = preview(db, user, body.inputs)
    if result['preview_hash'] != body.preview_hash: raise HTTPException(409, 'Источники изменились. Пересчитайте сценарий перед сохранением')
    version = current.snapshot['revision']+1 if current else 1
    snapshot = {**result, 'scenario_id': scenario_id, 'revision': version, 'previous_revision_id': current.id if current else None,
        'copied_from': body.copied_from, 'command_key': str(body.request_key)}
    row = Record(tenant_id=user['tenant_id'], sku_id=None, kind=KIND,
        # The existing unique constraint serializes competing revisions on both databases.
        request_key=str(uuid5(NAMESPACE_URL, 'product-economics:'+scenario_id+':'+str(version))),
        request_hash=request_hash, fingerprint=costs.digest(snapshot), snapshot=snapshot, created_by=user['id'])
    db.add(row); db.flush()
    log(db, user, 'finance.product_scenario_saved', {'id': row.id, 'scenario_id': scenario_id, 'revision': version})
    return {'id': row.id, 'snapshot': snapshot, 'unchanged': False}


def listing(db, user, month, *, live_sources=None):
    access(user)
    pnl.month_dates(month)
    rows = db.scalars(select(Record).where(Record.tenant_id == user['tenant_id'], Record.kind == KIND,
        Record.snapshot['inputs']['month'].as_string() == month).order_by(Record.created_at, Record.id))
    result = {}
    for row in rows:
        if costs.digest(row.snapshot) != row.fingerprint: raise HTTPException(409, 'Целостность сценария нарушена')
        key = row.snapshot['scenario_id']
        if key not in result or row.snapshot['revision'] > result[key]['snapshot']['revision']:
            result[key] = {'id': row.id, 'snapshot': row.snapshot}
    live = live_sources if live_sources is not None else sources(db, user, month)
    live_by_offer = {r['offer_id']: r['source'] for r in live['items']}
    for item in result.values():
        saved = item['snapshot']
        fresh = [{'offer_id': s['offer_id'], 'source': live_by_offer.get(s['offer_id'])} for s in saved['sources']]
        item['has_new_data'] = costs.digest(fresh) != saved['source_hash']
    return {'items': list(result.values())}


def pnl_plan(db, user, month, revision_id):
    row = revision(db, user, revision_id)
    snapshot = row.snapshot
    if snapshot['inputs']['month'] != month: raise HTTPException(422, 'Сценарий относится к другому месяцу')
    actual = pnl.report(db, user, month)
    actual_rows = {r['code']: r for r in actual['rows']}
    result = {**snapshot['pnl'], 'rows': [dict(r) for r in snapshot['pnl']['rows']]}
    for r in result['rows']:
        fact = actual_rows.get(r['code'])
        value = fact['amount'] if fact and fact['complete'] else None
        r.update(actual=value, deviation=serial_money(number(value)-number(r['plan'])) if value is not None and r['plan'] is not None else None,
            href='/finance/unit?month='+month+'&revision='+row.id,
            evidence_href=fact['auto']['href'] if fact else '/finance/pnl/auto?month='+month)
    start, end = pnl.month_dates(month)
    accounts = money_v2.accounts_of(db, user['tenant_id'])
    through = [money_v2.loaded_through(db, user['tenant_id'], a.id, 'finance', start, min(end, costs.business_today(db, user['tenant_id'])-timedelta(days=1))) for a in accounts.values()]
    cutoff = end if actual['status'] == 'closed' else min(through) if through and all(through) else None
    remaining = [d for i in snapshot['items'] for d in i['days'] if cutoff and d['day'] > str(cutoff)]
    forecast = sum((number(d['totals']['profit']) for d in remaining), ZERO) if actual['status'] != 'closed' and cutoff and all(d['totals']['profit'] is not None for d in remaining) else None
    actual_contribution = None
    if cutoff and actual['status'] != 'closed':
        partial = money_v2.finance(db, user, start, cutoff, by_offer=True)
        wanted = {i['offer_id'] for i in snapshot['items']}
        parts = [p for p in partial['products'] if p.get('offer_id') in wanted]
        if all(p['profit'] is not None and p['fees_complete'] and p['payout_known'] and p['unit_basis_known'] for p in parts):
            actual_contribution = sum((number(p['profit']) for p in parts), ZERO)
    return {**result, 'month': month, 'revision_id': row.id, 'scenario_name': snapshot['inputs']['name'],
        'actual_status': actual['status'], 'actual_through': str(cutoff) if cutoff else None,
        'actual_product_contribution': serial_money(actual_contribution), 'remaining_product_forecast': serial_money(forecast),
        'projected_product_contribution': serial_money(actual_contribution+forecast) if actual_contribution is not None and forecast is not None else None,
        'shared_actual': sources(db, user, month)['shared'], 'settings': actual['settings']}


def compare_revisions(db, user, revision_id, baseline_id):
    selected, baseline = revision(db, user, revision_id), revision(db, user, baseline_id)
    if selected.snapshot['inputs']['month'] != baseline.snapshot['inputs']['month']:
        raise HTTPException(422, 'Для сравнения выберите сценарии одного месяца')
    before = {r['code']: r for r in baseline.snapshot['pnl']['rows']}
    return {'revision_id': selected.id, 'baseline_id': baseline.id,
        'baseline_name': baseline.snapshot['inputs']['name'], 'name': selected.snapshot['inputs']['name'],
        'rows': [{'code': r['code'], 'label': r['label'], 'before': before[r['code']]['plan'], 'after': r['plan'],
            'delta': serial_money(number(r['plan'])-number(before[r['code']]['plan'])) if r['plan'] is not None and before[r['code']]['plan'] is not None else None}
            for r in selected.snapshot['pnl']['rows']]}
