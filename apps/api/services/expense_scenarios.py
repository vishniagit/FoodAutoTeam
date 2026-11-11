"""Dated expense assumptions, separate from immutable marketplace facts.

Both unit economics and expense structure use these exact per-product deltas.
No tariff assumption is ever posted as an actual expense or sent to a seller.
"""
from collections import defaultdict
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select, text

from ..calculation_models import CalculationRecord
from ..marketplace_work_models import MarketplaceFact, MarketplaceAccount
from ..models import SKU
from ..opex_models import CashPolicy
from ..security import permissions
from . import calculation_center, money_v2
from .audit import log
from .marketplace_reports import today

KIND = 'marketplace_expense_plan'
ZERO = Decimal(0)
FIELDS = {
    'commission_pct': ('commission', 'Комиссия, %', 'percent'),
    'acquiring_pct': ('acquiring', 'Эквайринг, %', 'percent'),
    'ads_pct': ('ads', 'Реклама площадки, %', 'percent'),
    'logistics_per_unit': ('logistics', 'Логистика, ₽/ед.', 'unit'),
    'storage_per_unit': ('storage', 'Хранение, ₽/ед.', 'unit'),
    'other_per_unit': ('other', 'Прочие расходы площадки, ₽/ед.', 'unit'),
}


def money(value):
    return format(Decimal(value).quantize(Decimal('.01'), rounding=ROUND_HALF_UP), '.2f')


class Overrides(BaseModel):
    model_config = ConfigDict(extra='forbid')
    commission_pct: Decimal | None = Field(None, ge=0, le=100, max_digits=10, decimal_places=6)
    acquiring_pct: Decimal | None = Field(None, ge=0, le=100, max_digits=10, decimal_places=6)
    ads_pct: Decimal | None = Field(None, ge=0, le=100, max_digits=10, decimal_places=6)
    logistics_per_unit: Decimal | None = Field(None, ge=0, le=10000000, max_digits=18, decimal_places=6)
    storage_per_unit: Decimal | None = Field(None, ge=0, le=10000000, max_digits=18, decimal_places=6)
    other_per_unit: Decimal | None = Field(None, ge=0, le=10000000, max_digits=18, decimal_places=6)

    @field_validator('*', mode='before')
    @classmethod
    def exact(cls, value):
        if isinstance(value, (bool, float)):
            raise ValueError('Передавайте точные десятичные строки')
        return value


class PlanInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_id: str | None = Field(None, max_length=64)
    request_key: UUID
    effective_on: date
    source_ref: str = Field(min_length=3, max_length=1000)
    overrides: Overrides

    @field_validator('source_ref')
    @classmethod
    def source(cls, value):
        value = value.strip()
        if len(value) < 3:
            raise ValueError('Укажите основание плановых расходов')
        return value


def plans(db, tenant, sku_ids=None):
    query = select(CalculationRecord).where(CalculationRecord.tenant_id == tenant, CalculationRecord.kind == KIND)
    if sku_ids is not None:
        query = query.where(CalculationRecord.sku_id.in_(list(sku_ids) or ['']))
    rows = db.scalars(query.order_by(CalculationRecord.created_at, CalculationRecord.id))
    result = {}
    for row in rows:
        key = (row.sku_id, row.snapshot['provider'])
        if key not in result or row.snapshot['revision'] > result[key]['revision']:
            result[key] = {**row.snapshot, 'id': row.id}
    return result


def save(db, user, sku_id, provider, body):
    calculation_center.allowed(user, 'finance.write')
    calculation_center.whole_workspace(user)
    receipt = db.scalar(select(CalculationRecord).where(
        CalculationRecord.tenant_id == user['tenant_id'], CalculationRecord.request_key == str(body.request_key)))
    fingerprint = calculation_center.digest({'sku_id': sku_id, 'provider': provider, **body.model_dump(mode='json')})
    if receipt:
        if receipt.kind != KIND or receipt.request_hash != fingerprint:
            raise HTTPException(409, 'Ключ сохранения уже использован для других параметров')
        return {**receipt.snapshot, 'id': receipt.id, 'unchanged': True}
    if db.get_bind().dialect.name == 'sqlite':
        db.execute(text('UPDATE skus SET id=id WHERE 0=1'))
    sku = db.scalar(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id == sku_id).with_for_update())
    if sku is None:
        raise HTTPException(404, 'Товар не найден')
    # A concurrent identical request may have finished while this SKU lock
    # was waiting. Its immutable receipt wins over the stale expected_id.
    receipt = db.scalar(select(CalculationRecord).where(
        CalculationRecord.tenant_id == user['tenant_id'], CalculationRecord.request_key == str(body.request_key)))
    if receipt:
        if receipt.kind != KIND or receipt.request_hash != fingerprint:
            raise HTTPException(409, 'Ключ сохранения уже использован для других параметров')
        return {**receipt.snapshot, 'id': receipt.id, 'unchanged': True}
    current = plans(db, user['tenant_id'], [sku_id]).get((sku_id, provider))
    if (current['id'] if current else None) != body.expected_id:
        raise HTTPException(409, 'План изменился. Обновите данные перед сохранением')
    if body.overrides.ads_pct is not None:
        policy = db.scalar(select(CashPolicy.ads_source).where(CashPolicy.tenant_id == user['tenant_id']))
        if policy == 'bank':
            raise HTTPException(422, 'Для плана рекламы выберите источником рекламы отчёты площадок в расходах')
    snapshot = {'sku_id': sku_id, 'provider': provider, 'revision': (current['revision'] if current else 0) + 1,
                'effective_on': str(body.effective_on), 'source_ref': body.source_ref,
                'overrides': body.overrides.model_dump(mode='json'), 'basis': 'scenario_only'}
    row = CalculationRecord(tenant_id=user['tenant_id'], sku_id=sku_id, kind=KIND,
        request_key=str(body.request_key), request_hash=fingerprint, fingerprint=calculation_center.digest(snapshot),
        snapshot=snapshot, created_by=user['id'])
    db.add(row); db.flush()
    log(db, user, 'finance.expense_plan_saved', {'id': row.id, 'sku_id': sku_id, 'provider': provider, 'revision': snapshot['revision']})
    return {**snapshot, 'id': row.id, 'unchanged': False}


def period(db, tenant, since=None, until=None):
    """Default to a common closed window with actually published finance rows."""
    if until is None and since is None:
        ends = list(db.scalars(select(func.max(MarketplaceFact.day)).join(MarketplaceAccount,
            (MarketplaceAccount.id == MarketplaceFact.account_id) & (MarketplaceAccount.tenant_id == MarketplaceFact.tenant_id))
            .where(MarketplaceFact.tenant_id == tenant, MarketplaceFact.kind == 'finance',
                   MarketplaceAccount.provider.in_(['wb', 'ozon'])).group_by(MarketplaceFact.account_id)))
        end = min([today() - timedelta(days=1), *(d for d in ends if d is not None)])
        return end - timedelta(days=29), end
    from .workspace_v2 import period as selected_period
    return selected_period(since, until)


def project(item, plan, *, mode, complete, ads_allowed):
    """Replace each chosen expense once; retain all unconfigured actual lines."""
    revenue, units = Decimal(item['revenue']), item['units']
    actual = {key: Decimal(value) for key, value in item.get('expense_groups', {}).items()}
    selected = dict(actual)
    overrides = {key: value for key, value in (plan or {}).get('overrides', {}).items() if value is not None}
    reason = None
    if mode == 'plan' and overrides:
        if not complete or not item['fees_complete'] or not item['payout_known']:
            reason = 'Для плана нужен полный финансовый отчёт площадки'
        elif not item.get('unit_basis_known', True) or units is None:
            reason = 'Неизвестна кратность предложения; подтвердите единицы товара'
        elif revenue <= 0 or units <= 0:
            reason = 'Нет положительной выручки и количества для расчёта ставок'
        elif 'ads_pct' in overrides and not ads_allowed:
            reason = 'Реклама учитывается из другого источника; сначала согласуйте её источник в расходах'
        else:
            for field, value in overrides.items():
                key, _, basis = FIELDS[field]
                selected[key] = Decimal(money(Decimal(value) * (revenue / 100 if basis == 'percent' else units)))
    projected = mode == 'plan' and bool(overrides) and reason is None
    delta = {key: selected.get(key, ZERO) - actual.get(key, ZERO) for key in set(actual) | set(selected)} if projected else {}
    difference = sum(delta.values(), ZERO)
    payout = Decimal(item['payout']) - difference if item['payout_known'] and item['fees_complete'] and complete and reason is None else None
    cogs = Decimal(item['cogs']) if item['cogs'] is not None else None
    profit = payout - cogs if payout is not None and cogs is not None else None
    details = []
    for key, label in money_v2.GROUPS.items():
        if key == 'wb_estimate':
            continue
        before = actual.get(key, ZERO) if complete and item['fees_complete'] and item['payout_known'] else None
        value = selected.get(key, ZERO) if before is not None and reason is None else None
        details.append({'key': key, 'label': label, 'amount': money(value) if value is not None else None,
                        'actual_amount': money(before) if before is not None else None,
                        'share': str(value * 100 / revenue) if value is not None and revenue > 0 else None,
                        'per_unit': str(value / units) if value is not None and units is not None and units > 0 and item.get('unit_basis_known', True) else None,
                        'actual_share': str(before * 100 / revenue) if before is not None and revenue > 0 else None,
                        'actual_per_unit': str(before / units) if before is not None and units is not None and units > 0 and item.get('unit_basis_known', True) else None,
                        'planned': projected and any(FIELDS[f][0] == key for f in overrides)})
    return {'payout': payout, 'profit': profit, 'delta': delta, 'details': details,
            'state': 'blocked' if reason else 'plan' if projected else 'fact', 'reason': reason,
            'profit_delta_known': difference if cogs is not None else ZERO}


@money_v2.per_session
def listing(db, user, since, until, mode='fact', provider='all'):
    calculation_center.allowed(user, 'finance.read')
    calculation_center.whole_workspace(user)
    tenant = user['tenant_id']
    accounts = money_v2.accounts_of(db, tenant)
    providers = sorted({a.provider for a in accounts.values() if provider == 'all' or a.provider == provider})
    stored = plans(db, tenant)
    items, shared, quality, impacts = [], [], [], {}
    configured = applied = blocked = 0
    quality_seen = set()
    for system in providers:
        finance = money_v2.finance(db, user, since, until, provider=system)
        sources = finance['providers']
        complete = bool(sources) and all(p['complete'] and not p['estimate'] for p in sources)
        # An unresolved policy already uses marketplace accruals provisionally.
        # Bank-source advertising must never be charged again as marketplace ads.
        ads_allowed = finance['total']['ads_source'] != 'bank'
        impacts[system] = {'groups': defaultdict(lambda: ZERO), 'known': ZERO, 'total': ZERO}
        for gap in finance['gaps']:
            if gap.get('key') == 'opex':
                continue
            global_gap = gap['key'] in {'unclassified', 'ads_source'}
            key = gap['key'] if global_gap else system + ':' + gap['key']
            if key in quality_seen:
                continue
            quality_seen.add(key)
            title = gap['title']
            prefix = money_v2.PROVIDERS.get(system, system) + ': '
            quality.append({'key': key, 'title': title if global_gap or title.startswith(prefix) else prefix + title})
        for row in finance['products']:
            if row.get('shared'):
                shared.append({'provider': system, 'amount': money(-Decimal(row['fees'])), 'label': row['name']})
                continue
            plan = stored.get((row['id'], system))
            if plan and any(v is not None for v in plan['overrides'].values()):
                configured += 1
            result = project(row, plan, mode=mode, complete=complete, ads_allowed=ads_allowed)
            if result['state'] == 'plan': applied += 1
            if result['state'] == 'blocked': blocked += 1
            impact = impacts[system]
            for key, value in result['delta'].items(): impact['groups'][key] += value
            impact['total'] += sum(result['delta'].values(), ZERO)
            impact['known'] += result['profit_delta_known']
            units, revenue = row['units'], Decimal(row['revenue'])
            each = lambda value: money(value / units) if value is not None and units is not None and units > 0 and complete and row.get('unit_basis_known', True) else None
            profit = result['profit']
            items.append({**{key: row.get(key) for key in ['id', 'code', 'name', 'photo_url', 'version']},
                'provider': system, 'units': units if complete and row.get('unit_basis_known', True) else None, 'units_before': 0, 'recent': True,
                'seller_price': each(revenue), 'current_price': None, 'buyer_price': None, 'previous_price': None,
                'price_change': None, 'marketplace_discount': None, 'payout': each(result['payout']),
                'payout_share': float(result['payout'] * 100 / revenue) if result['payout'] is not None and revenue > 0 else None,
                'includes_logistics': complete and row['fees_complete'], 'cost': each(Decimal(row['cogs'])) if row['cogs'] is not None else None,
                'profit': each(profit), 'margin': float(profit * 100 / revenue) if profit is not None and revenue > 0 else None,
                'period_revenue': money(revenue), 'period_profit': money(profit) if profit is not None else None,
                'expense_details': result['details'], 'plan': plan, 'scenario_state': result['state'], 'scenario_reason': result['reason'],
                'source_complete': complete and row['fees_complete'] and row['payout_known'], 'ads_override_allowed': ads_allowed})
    serialized = {p: {'groups': {k: money(v) for k, v in v['groups'].items()}, 'total': money(v['total']), 'known': money(v['known'])} for p, v in impacts.items()}
    return {'since': str(since), 'until': str(until), 'before_since': str(since), 'mode': mode, 'items': items,
            'shared': shared, 'quality': quality, 'impacts': serialized,
            'scenario': {'mode': mode, 'configured': configured, 'applied': applied, 'blocked': blocked},
            'can_write': 'finance.write' in permissions(user),
            'note': 'После отнесённых расходов площадок и себестоимости. Общие и собственные расходы бизнеса показаны отдельно в структуре расходов.'}


def apply_structure(actual, scenario):
    """The same plan changes the matching expense rows, never the source ledger."""
    result = deepcopy(actual)
    result['scenario'] = scenario['scenario']
    total_delta = known_delta = ZERO
    by_key = defaultdict(lambda: ZERO)
    for provider, impact in scenario['impacts'].items():
        total_delta += Decimal(impact['total']); known_delta += Decimal(impact['known'])
        for key, value in impact['groups'].items(): by_key[key] += Decimal(value)
    revenue, units = Decimal(result['total']['revenue']), Decimal(result['total']['units']) if result['total']['units'] is not None else None
    def ratio(value, denominator):
        return str((value / denominator).quantize(Decimal('.000001'))) if denominator is not None and denominator > 0 else None
    for row in result['rows']:
        row['previous_share'] = row['share']
        key = 'ads' if row['key'] == 'ads_marketplace' else row['key']
        delta = by_key.get(key, ZERO)
        if delta and row['amount'] is not None:
            value = Decimal(row['amount']) + delta
            row.update(amount=money(value), share=ratio(value * 100, revenue), per_unit=ratio(value, units), source='Плановые условия + неизменённые расходы отчётов')
        for part in row.get('providers', []):
            part['previous_share'] = part.get('share')
            change = Decimal(scenario['impacts'].get(part['provider'], {}).get('groups', {}).get(key, '0'))
            if change and part['amount'] is not None:
                value = Decimal(part['amount']) + change
                part.update(amount=money(value), share=ratio(value * 100, Decimal(part['revenue'])), per_unit=ratio(value, Decimal(part['units'])) if part.get('units') is not None else None)
    for group in result['group_totals']:
        group['previous_share'] = group['share']
        selected = [r for r in result['rows'] if (r['group'] not in {'marketplace', 'goods'} if group['key'] == 'business' else r['group'] == group['key'])]
        if selected and all(r['amount'] is not None for r in selected):
            value = sum((Decimal(r['amount']) for r in selected), ZERO)
            group.update(amount=money(value), share=ratio(value * 100, revenue))
    for key, delta in [('profit_net', total_delta), ('profit_net_known', known_delta)]:
        if result['total'][key] is not None:
            value = Decimal(result['total'][key]) - delta
            result['total'][key] = money(value); result['total'][key + '_share'] = ratio(value * 100, revenue)
    result['previous'] = {'since': actual['since'], 'until': actual['until'], 'total': actual['total']}
    result['months'] = []
    if scenario['scenario']['blocked']:
        result['quality'].append({'key': 'blocked_plans', 'title': 'Часть планов не рассчитана: проверьте полноту отчётов и источник рекламы'})
        for key in ['profit_net', 'profit_net_share', 'profit_net_known', 'profit_net_known_share']:
            result['total'][key] = None
    return result
