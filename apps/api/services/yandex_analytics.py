"""Validated follow-up reports. Payments and advertising never feed P&L twice."""
import re
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import select

from ..connectors.http import ResponseError
from ..marketplace_work_models import MarketplaceFact as Fact
from .yandex_market import day, identity, integer, money, prune, timestamp


MONTHS = {'январь': 1, 'февраль': 2, 'март': 3, 'апрель': 4, 'май': 5, 'июнь': 6, 'июль': 7,
          'август': 8, 'сентябрь': 9, 'октябрь': 10, 'ноябрь': 11, 'декабрь': 12}
AD_COUNTS = ('shows', 'showsWithFee', 'clicks', 'clicksVendorWithFee', 'orderedCount', 'orderItemsWithFee', 'orderItemsDeliveredWithFee')
AD_MONEY = ('orderedAmount', 'ordersGvmDeliveredWithFee', 'cost', 'realCost', 'billedAmount', 'deductedBonuses')


def is_total(value):
    """Key indicators end with a cumulative «Итого с DD.MM.YYYY» line; it is not a calendar period."""
    return isinstance(value, str) and value.strip().lower().startswith('итого')


def merge_ad_rows(values):
    """Market may return one offer on several lines of the same sheet (e.g. a nameless
    legacy line with a few shows). Sum such lines instead of rejecting the whole report."""
    merged, order = {}, []
    for raw in values:
        key = (raw.get('_report_type'), raw.get('_sheet'), raw.get('saleCampaignId'),
               str(raw.get('offerId') or raw.get('shopSku') or ''), raw.get('date'))
        if key not in merged:
            merged[key] = dict(raw); order.append(key); continue
        row = merged[key]
        for field in AD_COUNTS:
            if raw.get(field) is not None:
                row[field] = integer(row.get(field) or 0, zero=True)+integer(raw[field], zero=True)
        for field in AD_MONEY:
            if raw.get(field) is not None:
                row[field] = float(numeric(row.get(field) or 0)+numeric(raw[field]))
        for field in ('offerName', 'saleCampaignName'):
            if not row.get(field) and raw.get(field): row[field] = raw[field]
        row['costRevenueRatio'] = None
        row['_merged_rows'] = row.get('_merged_rows', 1)+1
    return [merged[key] for key in order]


def period(value, aggregation):
    """Only explicit calendar ranges are accepted; no distribution by day."""
    if not isinstance(value, str): raise ResponseError('invalid_yandex_indicator_period')
    dates = re.findall(r'\d{4}-\d{2}-\d{2}|\d{2}\.\d{2}\.\d{4}', value)
    if len(dates) == 2:
        start, end = map(day, dates)
    elif aggregation == 'MONTH' and re.fullmatch(r'\d{4}-\d{2}', value):
        start = date.fromisoformat(value+'-01')
        end = date(start.year+start.month//12, start.month%12+1, 1)-timedelta(days=1)
    elif aggregation == 'MONTH' and (named := re.fullmatch(r'([А-Яа-яЁё]+)\s+(\d{4})', value.strip())) and named.group(1).lower() in MONTHS:
        start = date(int(named.group(2)), MONTHS[named.group(1).lower()], 1)
        end = date(start.year+start.month//12, start.month%12+1, 1)-timedelta(days=1)
    elif aggregation == 'WEEK' and re.fullmatch(r'\d{4}-W\d{2}', value):
        start = date.fromisocalendar(int(value[:4]), int(value[-2:]), 1); end = start+timedelta(days=6)
    else: raise ResponseError('invalid_yandex_indicator_period')
    if end < start or (end-start).days > 31: raise ResponseError('invalid_yandex_indicator_period')
    return start, end


def numeric(value):
    try:
        if isinstance(value, bool): raise ValueError()
        result = Decimal(str(value))
        if not result.is_finite() or abs(result) >= Decimal('1e15'): raise ValueError()
        return result
    except (ValueError, InvalidOperation): raise ResponseError('invalid_yandex_indicator') from None


def capture(db, job, account, rows):
    from .marketplace_work import save_fact, digest, upsert_offer
    from .yandex_payments import label
    missing = [r for r in rows if r.get('_sheet') == 'report_unavailable']
    available = [r for r in rows if r.get('_sheet') == 'report_available']
    values = [r for r in rows if r.get('_sheet') not in ('report_unavailable', 'report_available')]
    if job.kind == 'ads': values = merge_ad_rows(values)
    records = {}
    repetitions = Counter()
    for raw in values:
        sku, when, amount, quantity = '', job.since, None, None
        if job.kind == 'funnel':
            aggregation = raw.get('_aggregation')
            if aggregation not in ('WEEK', 'MONTH'): raise ResponseError('invalid_yandex_indicator_period')
            if is_total(raw.get('period')): continue
            start, end = period(raw.get('period'), aggregation)
            # Retain complete source periods, even outside the selected local
            # window. The reader selects fully contained weeks/months.
            when = start
            for key in ('shows','ordersDelivered','orderItemsDelivered'):
                if raw.get(key) is not None: integer(raw[key], zero=True)
            for key in ('toCartConversion','toOrderConversion'):
                if raw.get(key) is not None and not 0 <= numeric(raw[key]) <= 100: raise ResponseError('invalid_yandex_conversion')
            for key in ('gmv','servicesWithoutPromotion','promotionServices'):
                if raw.get(key) is not None: money(raw[key])
            raw = {**raw, '_period_since': str(start), '_period_until': str(end)}
            source, category = aggregation+':'+str(start), aggregation
            amount = money(raw['gmv']) if raw.get('gmv') is not None else None
            quantity = raw.get('ordersDelivered')
        elif job.kind == 'payments':
            at = timestamp(raw.get('transactionDate'))
            when = at.date()
            category = label('transactionType', raw.get('transactionType')) or 'unknown'
            amount = money(raw.get('transactionSum'))
            if raw.get('bankSum') is not None: money(raw['bankSum'])
            bank_day = str(day(raw['bankOrderDate'])) if raw.get('bankOrderDate') else None
            sku = identity(raw['shopSku']) if raw.get('shopSku') else ''
            if raw.get('transactionId') not in (None, ''):
                source = identity(raw['transactionId'])
            else:
                key = digest([at.isoformat(), str(raw.get('orderId') or ''), sku, category,
                              label('transactionSource', raw.get('transactionSource')),
                              label('paymentStatus', raw.get('paymentStatus')), format(amount or Decimal(0), '.2f'),
                              str(raw.get('bankOrderId') or ''), bank_day, str(raw.get('partnerId') or '')])
                repetitions[key] += 1
                source = f'row:{key}:{repetitions[key]}'
        elif job.kind == 'ads':
            report_type = raw.get('_report_type')
            if report_type not in ('shows-boost','boost-consolidated'): raise ResponseError('invalid_yandex_ad_report')
            category = report_type
            sku = str(raw.get('offerId') or raw.get('shopSku') or '')
            if raw.get('date'): when = day(raw['date'])
            raw = {**raw, '_period_since': str(job.since), '_period_until': str(job.until)}
            source = digest([report_type, str(job.since), str(job.until), raw.get('_sheet'), raw.get('saleCampaignId'), sku, raw.get('date')])
            cost_key = 'billedAmount' if report_type == 'boost-consolidated' else 'realCost' if raw.get('_sheet') == 'business_shows_boost_consolidated_campaigns' else 'cost'
            amount = money(raw[cost_key]) if raw.get(cost_key) is not None else None
            for key in ('shows','showsWithFee','clicks','orderItemsWithFee','orderItemsDeliveredWithFee','orderedCount'):
                if raw.get(key) is not None: integer(raw[key], zero=True)
        elif job.kind == 'promos':
            category = raw.get('_sheet')
            if category == 'promo':
                source = 'promo:'+identity(raw.get('id'))
                when = day((raw.get('period') or {}).get('dateTimeFrom'))
                if day((raw.get('period') or {}).get('dateTimeTo')) < when:
                    raise ResponseError('invalid_yandex_promo')
            elif category == 'promo_offer':
                sku = identity(raw.get('offerId')); source = 'offer:'+digest([raw.get('_promo_id'), sku])
            else: raise ResponseError('invalid_yandex_promo')
        elif job.kind in ('reviews', 'questions'):
            when = day(raw.get('createdAt'))
            if not job.since <= when <= job.until: continue
            if job.kind == 'reviews':
                source = identity(raw.get('feedbackId')); sku = str((raw.get('identifiers') or {}).get('offerId') or '')
                rating = (raw.get('statistics') or {}).get('rating')
                if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5: raise ResponseError('invalid_yandex_rating')
                if not isinstance(raw.get('needReaction'), bool): raise ResponseError('invalid_yandex_reaction')
                quantity = rating; category = 'waiting' if raw['needReaction'] else 'processed'
            else:
                source = identity((raw.get('questionIdentifiers') or {}).get('id'))
                sku = str((raw.get('questionIdentifiers') or {}).get('offerId') or '')
                if not isinstance(raw.get('_answered'), bool): raise ResponseError('invalid_yandex_answer')
                category = 'answered' if raw['_answered'] else 'waiting'
        else: raise ResponseError('contract_not_verified')
        record = (sku, when, category, amount, quantity, raw)
        if source in records and records[source] != record: raise ResponseError('conflicting_yandex_report_rows')
        records[source] = record
    if job.kind in ('reviews', 'questions'):
        prune(db, job, records)
    elif job.kind == 'promos':
        for fact in db.scalars(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == job.kind)):
            if fact.source_id not in records: db.delete(fact)
    elif job.kind == 'ads':
        # Period reports are not additive across overlapping requests. Keep
        # their identity so the read model can select one exact period.
        verified = {r.get('_report_type') for r in available} | {r.get('_report_type') for r in values}
        for fact in db.scalars(select(Fact).where(Fact.tenant_id == job.tenant_id, Fact.account_id == account.id, Fact.kind == 'ads')):
            if (fact.raw.get('_period_since') == str(job.since) and fact.raw.get('_period_until') == str(job.until)
                    and fact.category in verified and fact.source_id not in records):
                db.delete(fact)
    for source, (sku, when, category, amount, quantity, raw) in records.items():
        if sku: upsert_offer(db, account, sku, sku)
        save_fact(db, job, source, sku, when, category, amount, quantity, raw)
    job.result = {'operations': len(records), 'available_reports': len(available), 'missing_reports': missing,
                  **({'coverage_scope': 'partial'} if missing else {}),
                  **({'aggregation': 'WEEK_AND_MONTH', 'daily_values_available': False} if job.kind == 'funnel' else {})}


def read_model(db, user, kind, facts, since, until, aggregation, head, metric, any_known):
    """Yandex's distinct report semantics, presented inside shared sections."""
    from collections import defaultdict
    rows, metrics, columns, lines, series, groups = [], [], [], [], [], []
    if kind == 'funnel':
        selected = [f for f in facts if f.category == aggregation and f.raw.get('_period_until', '') <= str(until)]
        for f in selected:
            raw = f.raw
            costs = sum((money(raw[k]) for k in ('servicesWithoutPromotion','promotionServices') if raw.get(k) is not None), Decimal(0)) if all(raw.get(k) is not None for k in ('servicesWithoutPromotion','promotionServices')) else None
            rows.append({**head(f), 'period': raw.get('period'), 'shows': raw.get('shows'), 'to_cart': raw.get('toCartConversion'),
                'to_order': raw.get('toOrderConversion'), 'delivered': raw.get('ordersDelivered'), 'revenue': str(f.amount) if f.amount is not None else None,
                'cost': str(costs) if costs is not None else None})
        for key, label, unit in [('shows','Показы товаров','number'), ('delivered','Доставленные заказы','number'), ('revenue','Выручка по отчёту показателей','money'), ('cost','Расходы по отчёту показателей','money')]:
            values = [r[key] for r in rows]
            value = sum((numeric(v) for v in values), Decimal(0)) if values and all(v is not None for v in values) else None
            metrics.append(metric(key, label, value, unit))
        columns = [{'key':'period','label':'Период отчёта'},{'key':'shows','label':'Показы товаров'},
            {'key':'to_cart','label':'Конверсия в корзину','unit':'percent'},{'key':'to_order','label':'Конверсия в заказ','unit':'percent'},
            {'key':'delivered','label':'Доставлено заказов'},{'key':'revenue','label':'Выручка','unit':'money'},{'key':'cost','label':'Расходы','unit':'money'}]
        lines = [{'key':'shows','label':'Показы товаров','unit':'number'}]
        series = [{'date': r['period'], 'complete': True, 'values': {'shows': r['shows']}} for r in rows]
    elif kind == 'payments':
        from .yandex_payments import label, orders as bank_orders
        registry = bank_orders(db, user['tenant_id'])
        matched = {identity: item for item in registry.values() for identity in item['ids']}
        orders = {}
        for f in facts:
            raw = f.raw
            if since <= f.day <= until:
                rows.append({**head(f), 'transaction': None if f.source_id.startswith('row:') else f.source_id, 'amount': str(f.amount),
                    'status': label('paymentStatus', raw.get('paymentStatus')),
                    'type': label('transactionType', raw.get('transactionType')), 'source': label('transactionSource', raw.get('transactionSource')),
                    'order': str(raw.get('bankOrderId') or ''), 'bank_date': str(day(raw['bankOrderDate'])) if raw.get('bankOrderDate') else None, 'bank_amount': raw.get('bankSum'),
                    'bank_status': 'Подтверждено по журналу банка' if f.id in matched and matched[f.id]['received'] == matched[f.id]['amount'] and not matched[f.id]['conflict'] else 'Не подтверждено по журналу банка'})
            if raw.get('bankOrderId') and raw.get('bankOrderDate') and raw.get('bankSum') is not None:
                bank_date = day(raw['bankOrderDate'])
                if not since <= bank_date <= until: continue
                key = (f.account_id, str(raw['bankOrderId']), str(bank_date))
                amount = money(raw['bankSum'])
                if key in orders and orders[key]['amount'] != amount:
                    orders[key]['conflict'] = True
                else: orders.setdefault(key, {'amount': amount, 'conflict': False, 'date': str(bank_date)})
        grouped = defaultdict(Decimal)
        for (account_id, order, d), item in orders.items():
            if not item['conflict']: grouped[d] += item['amount']
            evidence = registry.get((account_id, order, d))
            confirmed = evidence and evidence['received'] == item['amount'] and not item['conflict']
            groups.append({'key':account_id+':'+order+':'+d,'label':'Поручение '+order+' от '+d+(' · противоречивые суммы' if item['conflict'] else ' · подтверждено по журналу банка' if confirmed else ' · поступление в банк не подтверждено'), 'amount':str(item['amount'])})
        metrics = [metric('operations','Операций в реестре',len(rows) if any_known else None),
                   metric('orders','Платёжных поручений Маркета',len(orders) if any_known else None),
                   metric('reported_transfers','Сумма поручений Маркета',sum((o['amount'] for o in orders.values()),Decimal(0)) if orders and not any(o['conflict'] for o in orders.values()) else Decimal(0) if any_known and not rows else None,'money')]
        metrics.append(metric('bank_confirmed','Подтверждено журналом банка',sum((o['received'] for key,o in registry.items() if key in orders and not o['conflict']),Decimal(0)) if orders else None,'money'))
        columns = [{'key':'day','label':'Дата транзакции'},{'key':'transaction','label':'ID транзакции'},{'key':'amount','label':'Сумма операции','unit':'money'},
                   {'key':'type','label':'Тип операции'},{'key':'source','label':'Источник операции'},
                   {'key':'status','label':'Статус Маркета'},{'key':'order','label':'Поручение'},{'key':'bank_date','label':'Дата поручения'},
                   {'key':'bank_amount','label':'Сумма поручения','unit':'money'},{'key':'bank_status','label':'Сверка с банком'}]
        series = [{'date':d,'complete':True,'values':{'amount':str(v)}} for d,v in sorted(grouped.items())]
        lines = [{'key':'amount','label':'Поручения по данным Маркета','unit':'money'}]
    elif kind == 'ads':
        # Only exact-period aggregate reports can be added. Overlapping
        # windows and product/campaign sheets are alternative representations.
        selected = [f for f in facts if f.raw.get('_period_since') == str(since) and f.raw.get('_period_until') == str(until)]
        spend = {'shows-boost': None, 'boost-consolidated': None}
        for f in selected:
            raw = f.raw; sheet = raw.get('_sheet')
            canonical = sheet in ('business_shows_boost_consolidated_campaigns','business_boost_consolidated')
            if canonical and f.amount is not None:
                spend[f.category] = (spend[f.category] or Decimal(0))+f.amount
            rows.append({**head(f), 'report': 'Буст показов' if f.category == 'shows-boost' else 'Буст продаж',
                **({'name': raw.get('saleCampaignName')} if sheet.endswith('_campaigns') and raw.get('saleCampaignName') else {}),
                'representation': 'По кампаниям' if sheet.endswith('_campaigns') else 'По товарам',
                'shows':raw.get('showsWithFee',raw.get('shows')),'clicks':raw.get('clicksVendorWithFee',raw.get('clicks')),
                'ordered':raw.get('orderItemsWithFee',raw.get('orderedCount')),'amount':str(f.amount) if f.amount is not None else None,
                'revenue':raw.get('ordersGvmDeliveredWithFee',raw.get('orderedAmount'))})
        metrics = [metric(key,'Расходы: '+('буст показов' if key=='shows-boost' else 'буст продаж'),value,'money') for key,value in spend.items()]
        columns = [{'key':k,'label':l,**({'unit':'money'} if k in ('amount','revenue') else {})} for k,l in [
            ('report','Отчёт'),('representation','Детализация'),('name','Товар / кампания'),('shows','Показы'),('clicks','Клики'),('ordered','Заказанные товары'),('amount','Расходы'),('revenue','Выручка отчёта')]]
    elif kind == 'promos':
        promotions = {f.source_id.removeprefix('promo:'): f for f in facts if f.category == 'promo'}
        for f in facts:
            raw = f.raw
            if f.category == 'promo':
                p = raw.get('period') or {}
                if p.get('dateTimeFrom') and (day(p['dateTimeFrom']) > until or day(p['dateTimeTo']) < since): continue
                rows.append({**head(f),'name':raw.get('name'), 'promotion':raw.get('name'),'status':'Участвует' if raw.get('participating') else 'Доступна',
                    'period':str(p.get('dateTimeFrom',''))+' — '+str(p.get('dateTimeTo','')), 'active':(raw.get('assortmentInfo') or {}).get('activeOffers'),
                    'terms':(raw.get('mechanicsInfo') or {}).get('type')})
            else:
                parent = promotions.get(str(raw.get('_promo_id')))
                params = (raw.get('params') or {}).get('discountParams') or {}
                rows.append({**head(f),'promotion':parent.raw.get('name') if parent else raw.get('_promo_id'), 'status':raw.get('status'),
                    'terms':'; '.join(k+': '+str(params[k])+' ₽' for k in ('price','promoPrice','maxPromoPrice') if params.get(k) is not None)})
        metrics = [metric('promos','Акций в каталоге Маркета',len(promotions) if any_known else None)]
        columns = [{'key':k,'label':l} for k,l in [('promotion','Акция'),('name','Товар'),('status','Участие'),('period','Период'),('terms','Условия'),('active','Участвующих товаров')]]
    elif kind in ('reviews','questions'):
        for f in facts:
            raw = f.raw; description = raw.get('description') or {}
            rows.append({**head(f),'text':raw.get('text') or '\n'.join(str(description.get(k) or '') for k in ('advantages','disadvantages','comment')).strip(),
                'rating':f.quantity if kind=='reviews' else None,'status':'Нужна реакция' if f.category=='waiting' else 'Обработано'})
        metrics = [metric('count','Отзывов' if kind=='reviews' else 'Вопросов',len(rows) if any_known else None),
                   metric('waiting','Нужна реакция',sum(f.category=='waiting' for f in facts) if any_known else None)]
        if kind=='reviews': metrics.append(metric('rating','Средняя оценка',sum((Decimal(f.quantity) for f in facts if f.quantity),Decimal(0))/len(facts) if facts else None))
        columns = [{'key':k,'label':l} for k,l in [('day','Дата'),('name','Товар'),('text','Текст'),('rating','Оценка'),('status','Реакция')]]
        daily = defaultdict(int)
        for f in facts: daily[str(f.day)]+=1
        series = [{'date':d,'complete':True,'values':{'count':v}} for d,v in sorted(daily.items())]
        lines = [{'key':'count','label':'Отзывов' if kind=='reviews' else 'Вопросов','unit':'number'}]
    return {'metrics':metrics,'rows':rows,'columns':columns,'lines':lines,'series':series,'groups':groups}
