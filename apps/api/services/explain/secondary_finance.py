"""Daily cash forecast and saved unit economics evidence."""
from collections import defaultdict
from copy import deepcopy
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select

from ...unit_sync_models import FFNorm
from .. import attention_rules as rules, cash_ledger, platform_core as core, platform_snapshots, product_economics, unit_sync_view
from .common import PROVIDERS, bad, decimal, gap, keys, link, month, term
from .drill import dated_key, entry, identity, mark, note, path_response

CENT = Decimal('.01')


def cash_warning(settings, account):
    forecast = account.get('forecast')
    return rules.evaluate(settings, 'forecast_gap', forecast.get('funding_gap')) if forecast else None


def annotate_cash(db, user, data):
    settings = rules.read(db, user)
    for account in data['cashflow']:
        mark(account, cash_warning(settings, account))
    return data


def cash(db, user, body, settings):
    core.authorize(user, 'finance.read')
    keys(body, {'account'})
    if body.metric not in ('net', 'funding_gap'):
        bad()
    code = identity(body, 'account')
    period = body.period
    data, _ = cash_ledger.marketplace_cashflow(db, user, period.since, period.until)
    accounts = [row for row in data if not code or row['code'] == code]
    if code and not accounts:
        raise HTTPException(404, 'Счёт не найден')
    href = '/finance/calendar'
    records, gaps = [], []
    for account in accounts:
        forecast = account['forecast']
        if not forecast:
            gaps.append(gap(account['name'] + ' · нет подтверждённого остатка или журнал неполон', href))
            continue
        daily = forecast['daily']
        signal = cash_warning(settings, account)
        if not daily:
            records.append(entry([(account['code'], account['name']), (None, 'Нет плановых движений'), (None, 'Сальдо')],
                account['code'], 'Сальдо без плановых движений', Decimal(0), 'Прогноз ДДС', href=href,
                attention=signal, basis={'gap': decimal(forecast['funding_gap']), 'balance': decimal(forecast['opening_cash'])}))
            continue
        ids = [row['external_ref'] for row in daily]
        visible = {row.id: row for row in db.scalars(cash_ledger.visible_query(db, user).where(cash_ledger.Entry.id.in_(ids)))}
        private = defaultdict(Decimal)
        if body.metric == 'funding_gap' and decimal(forecast['opening_cash']) < 0:
            records.append(entry([(account['code'], account['name']), (None, 'Начало прогноза'), (None, 'Начальный остаток')],
                account['code'], 'Начальный остаток', Decimal(0), 'Прогноз ДДС', href=href, attention=signal,
                basis={'balance': decimal(forecast['opening_cash']), 'gap': decimal(forecast['funding_gap'])}))
        for row in daily:
            day = row['day']
            source = visible.get(row['external_ref'])
            signed = decimal(row['amount']) * (1 if row['direction'] == 'in' else -1)
            if row['category'] == 'marketplace_payout':
                title = 'Ожидается от площадок · ' + row['source_ref']
                records.append(entry([(account['code'], account['name']), dated_key(day), (row['external_ref'], title)],
                    row['external_ref'], title, signed, 'График выплат', day=day, attention=signal,
                    href='/finance?tab=payouts', basis={'balance': decimal(row['balance']), 'gap': decimal(forecast['funding_gap'])}))
                continue
            if source is None:
                private[day] += signed
                continue
            title = source.counterparty or source.note or ('Плановое поступление' if signed >= 0 else 'Плановый платёж')
            records.append(entry([(account['code'], account['name']), dated_key(day), (source.id, title)],
                source.id, title, signed, 'Журнал плановых движений', day=day, attention=signal,
                href=link('/finance/expenses', tab='journal', operation=source.id),
                basis={'balance': decimal(row['balance']), 'gap': decimal(forecast['funding_gap'])}))
        for day, amount in private.items():
            balances = [decimal(row['balance']) for row in daily if row['day'] == day]
            records.append(entry([(account['code'], account['name']), dated_key(day), (None, 'Движения с ограниченным доступом')],
                f'{account["code"]}:{day}', 'Движения с ограниченным доступом', amount,
                'Прогноз ДДС', day=day, attention=signal,
                basis={'balance': min(balances), 'gap': decimal(forecast['funding_gap'])}))
    def aggregate(group):
        if not group:
            return None
        if body.metric == 'net':
            return sum(row.row.value for row in group)
        balances = defaultdict(list)
        for row in group:
            balances[row.coordinates[0][0]].append(row.basis['balance'])
        return sum(max(0, -min(values)) for values in balances.values())
    def formula(group, value, depth):
        if body.metric == 'net':
            return [term('Сумма по дням', value)]
        if depth == 0 and len(accounts) > 1:
            return [term('Сумма кассовых разрывов по счетам', value)]
        minimum = min((r.basis['balance'] for r in group), default=None)
        return [term('Дефицит при минимальном прогнозном остатке', max(0, -minimum) if minimum is not None else None)]
    def leaf(group, value):
        if body.metric == 'funding_gap':
            return [row.row.model_copy(update={'value': max(0, -row.basis['balance'])}) for row in group]
        return [row.row for row in group]
    return path_response(body, 'Кассовый разрыв' if body.metric == 'funding_gap' else 'Плановые движения', '₽',
        ('account', 'day', 'movement'), records, aggregate=aggregate, formula=formula,
        additive=body.metric == 'net', leaf=leaf, gaps=gaps, href=href,
        notes=[note('Плановые операции журнала', href)])


def annotate_unit(db, user, sources, scenarios):
    settings = rules.read(db, user)
    for row in sources['items']:
        norm = row['fulfillment']
        mark(norm, rules.metric_attention(settings, 'profit', decimal(row.get('actual_profit_per_unit'))))
    for scenario in scenarios['items']:
        for row in scenario['snapshot']['items']:
            mark(row, rules.metric_attention(settings, 'profit', decimal(row['totals']['profit'])))
    return scenarios


def unit(db, user, body, settings):
    core.authorize(user, 'finance.read')
    keys(body, {'offer', 'revision'})
    period = month(body)
    revision = identity(body, 'revision')
    offer = identity(body, 'offer')
    metric = body.metric
    labels = {'ff': 'Затраты фулфилмента на оффер', 'price': 'Выручка сценария', 'unit_cost': 'Себестоимость сценария',
              'expenses': 'Расходы сценария', 'profit': 'Прибыль сценария'}
    if metric not in labels or (metric == 'ff') == bool(revision):
        bad()
    href = link('/finance/unit', month=period)
    records, gaps = [], []
    value = None
    if metric == 'ff':
        if not offer:
            bad()
        loaded = platform_snapshots.read(db, user, 'product_economics', {'month': period},
                                         lambda: product_economics.sources(db, user, period))
        item = next((row for row in loaded['items'] if row['offer_id'] == offer), None)
        if item is None:
            raise HTTPException(404, 'Оффер не найден')
        units = unit_sync_view.enrich(db, user, period, {'items': [deepcopy(item)]})['items'][0]
        result = units['fulfillment']
        value = result['per_unit']
        if result['reason']:
            gaps.append(gap(result['reason'], href))
        formula = [term(labels[metric], value)]
        source_id = offer
        source = 'Финансовые начисления фулфилмента'
        if result['basis'] == 'ff_norms' and result['run_id']:
            norm = db.scalar(select(FFNorm).where(FFNorm.tenant_id == user['tenant_id'],
                FFNorm.sku_id == item['sku_id'], FFNorm.month == body.period.since, FFNorm.run_id == result['run_id'])
                .order_by(FFNorm.created_at.desc(), FFNorm.id.desc()).limit(1))
            if norm:
                formula = [term('Норма ФФ за единицу каталога', norm.actual if norm.actual is not None else norm.normative),
                           term('Единиц в оффере', item['factor'], '×', 'шт')]
                source_id, source = norm.id, 'Нормы фулфилмента'
        elif result['basis'] == 'system_actual':
            formula = [term('Начисления фулфилмента', item['actual']['expense_groups']['fulfillment']),
                       term('Продано офферов', item['actual']['units'], '÷', 'шт')]
        warning = rules.metric_attention(settings, 'profit', decimal(units.get('actual_profit_per_unit')))
        records.append(entry([(item['provider'], PROVIDERS[item['provider']]), (item['sku_id'], item['name']),
            (offer, source)], source_id, source, value, source, href=href, attention=warning))
        return path_response(body, labels[metric], '₽', ('provider', 'sku', 'scenario'), records,
            formula=lambda *_: formula, value=value, gaps=gaps, href=href, notes=[note(source, href)])
    snapshot = product_economics.revision(db, user, revision).snapshot
    if snapshot['inputs']['month'] != period:
        bad('Выберите месяц сохранённого сценария')
    wanted = [row for row in snapshot['items'] if not offer or row['offer_id'] == offer]
    if offer and not wanted:
        raise HTTPException(404, 'Оффер не найден в сценарии')
    title = snapshot['inputs']['name']
    for row in wanted:
        amount = decimal(row['totals'][metric])
        warning = rules.metric_attention(settings, 'profit', decimal(row['totals']['profit']))
        coordinates = [(row['provider'], PROVIDERS[row['provider']]), (row['sku_id'], row['name']),
                        (row['offer_id'], f'{title} · версия {snapshot["revision"]} · {row["external_sku"]}')]
        known = Decimal(0)
        first_record = len(records)
        for day in row['days']:
            value = decimal(day['totals'][metric])
            rounded = value.quantize(CENT) if value is not None else None
            if rounded == 0:
                if day['units'] == 0:
                    continue
                rounded = rounded.copy_abs()
            if rounded is not None:
                known += rounded
            records.append(entry(coordinates, f'{row["offer_id"]}:{day["day"]}', dated_key(day['day'])[1],
                rounded, 'Сохранённый сценарий', day=day['day'], href=href, attention=warning))
        if amount is None:
            gaps.append(gap(f'{row["name"]} · неполные цена, себестоимость или расходы', href))
        elif amount != known:
            records.append(entry(coordinates, f'{row["offer_id"]}:rounding', 'Округление до копеек',
                amount-known, 'Сохранённый сценарий', href=href, attention=warning))
        elif first_record == len(records):
            records.append(entry(coordinates, f'{row["offer_id"]}:no-quantity', 'В сценарии нет плановых продаж',
                amount, 'Сохранённый сценарий', href=href, attention=warning))
    amounts = [decimal(row['totals'][metric]) for row in wanted]
    return path_response(body, labels[metric], '₽', ('provider', 'sku', 'scenario'), records,
        value=sum(amounts) if amounts and all(amount is not None for amount in amounts) else None,
        formula=lambda group, value, depth: [term('Сумма по дням', value)], gaps=gaps, href=href,
        notes=[note('Сохранённая ревизия сценария', href)])
