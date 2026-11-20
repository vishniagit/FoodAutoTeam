"""Explain coverage and source arithmetic without exposing finance to other roles."""
from decimal import Decimal

from fastapi import HTTPException

from .. import ads_search, platform_core as core
from .contracts import ExplainResponse
from .drill import note
from .common import link

AD_URL = '/sales?tab=ads&marketing=campaigns'
MONEY_LABELS = {
    'spend': ('Расход по кластерам', '₽'), 'campaign_spend': ('Расход кампании WB', '₽'),
    'cpc': ('Цена клика', '₽'), 'drr': ('ДРР кластера', '%'), 'bid': ('Ставка кластера', '₽'),
    'cpm': ('Цена тысячи показов', '₽'), 'order_cost': ('Цена заказа', '₽'),
}
CLUSTER_LABELS = {**MONEY_LABELS, 'clicks': ('Клики в кластере', 'шт'), 'views': ('Показы в кластере', 'шт'),
                  'orders': ('Заказы в кластере', 'шт'), 'carts': ('Корзины в кластере', 'шт'), 'ctr': ('CTR кластера', '%'),
                  'avg_position': ('Средняя позиция кластера', 'место')}
SEARCH_LABELS = {'frequency': ('Частота запроса', 'шт'), 'avg_position': ('Средняя позиция', 'место'),
                 'orders': ('Заказы по запросу', 'шт'), 'visibility': ('Видимость', '%')}


def filters(body):
    if any(not isinstance(value, str) for value in body.filters.values()):
        raise HTTPException(422, 'Фильтры должны быть строками')
    return body.filters


def clusters(db, user, body, settings):
    core.authorize(user, 'sales.read')
    f = filters(body)
    if body.metric not in CLUSTER_LABELS:
        raise HTTPException(422, 'Неизвестный показатель кластеров')
    label, unit = CLUSTER_LABELS[body.metric]
    result = dict(label=label, unit=unit, value=None, period=body.period)
    data = ads_search.advertising(db, user, body.period, 'wb', f.get('account_id'), f.get('campaign_id'), f.get('sku'))
    if body.metric in MONEY_LABELS and not data['financial']:
        result['hidden'] = True
        result['gaps'] = [note('Суммы доступны с правом на финансы.')]
        return ExplainResponse(**result)
    chosen = next((row for row in data['campaigns'] if row['campaign_id'] == f.get('campaign_id')), None)
    if body.metric == 'campaign_spend' and chosen and chosen['reconciliation']:
        value = chosen['reconciliation']
        result['value'] = value['campaign']
        if value['clusters'] is not None or value['outside_clusters'] is not None:
            has_negative_delta = value['cluster_delta'] is not None and value['cluster_delta'] < 0
            entries = [
                {'key': 'clusters', 'label': 'Учтено в кластерах', 'value': value['clusters'], 'next': False},
                {'key': 'outside', 'label': 'Вне кластеров', 'value': value['outside_clusters'], 'next': False},
            ]
            if has_negative_delta:
                entries.append({'key': 'delta', 'label': 'Расхождение с кластерами', 'value': value['cluster_delta'], 'next': False})
            result['breakdown'] = {'dimension': 'coverage', 'label': 'Расход кампании и покрытие кластеров',
                                'items': entries, 'reconciled': value['campaign'] is not None and value['outside_clusters'] is not None and not has_negative_delta}
        result['facts'] = [{'label': 'Расход по зонам Поиск и Рекомендации', 'value': value['zones'], 'unit': '₽'},
                        {'label': 'Разница между расходом кампании и зон', 'value': value['zone_delta'], 'unit': '₽'}]
        result['gaps'] = [note('WB может скрывать кластеры с менее чем 100 показами. Зоны и кластеры — два среза одного расхода.')]
        if value['outside_clusters'] is None:
            result['gaps'].append(note('Для сверки нужны загруженные кластеры за все дни с данными кампании.'))
    elif row := next((row for row in data['clusters'] if row['phrase'] == f.get('phrase')), None):
        result['value'] = row.get(body.metric)
        if row.get('attention'):
            result['attention'] = [row['attention']]
        if body.metric == 'drr':
            result['gaps'] = [note('WB не передаёт выручку, атрибутированную кластеру.')]
        if body.metric in ('cpc', 'cpm', 'order_cost') and result['value'] is not None:
            divisor = {'cpc': ('Клики', 'clicks'), 'cpm': ('Показы', 'views'), 'order_cost': ('Заказы', 'orders')}[body.metric]
            result['formula'] = [{'label': 'Расход', 'value': row['spend'], 'unit': '₽'},
                                 {'label': divisor[0], 'value': row[divisor[1]], 'operator': '÷', 'unit': 'шт'}]
            if body.metric == 'cpm':
                result['formula'].append({'label': 'Показов в тысяче', 'value': Decimal(1000), 'operator': '×', 'unit': 'шт'})
    result['freshness'] = [note('WB · статистика кластеров и зон', href=AD_URL)]
    if f.get('from') == 'seo':
        result['freshness'] = [note('WB · рекламные показы карточек', href=link('/insights', tab='seo', sku=f.get('sku') or '',
                                                                              account=f.get('account_id') or ''))]
    return ExplainResponse(**result)


def search(db, user, body, settings):
    core.authorize(user, 'sales.read')
    f = filters(body)
    if body.metric not in SEARCH_LABELS:
        raise HTTPException(422, 'Неизвестный показатель поисковых запросов')
    metric = body.metric
    data = ads_search.search_report(db, user, body.period, f.get('account_id'), f.get('sku'),
                                    term=f.get('phrase'))
    label, unit = SEARCH_LABELS[metric]
    row = next((row for row in data['rows'] if row['phrase'] == f.get('phrase')), None)
    point = row.get(metric) or {} if row else {}
    value = point.get('current')
    href = link('/insights', tab='seo', sku=f.get('sku') or '', account=f.get('account_id') or '')
    notes = [note('WB · поисковые запросы по нашим карточкам', href=href, updated_at=data['last_success'])]
    if row:
        notes.append(note(f"Период показателя: {row['since']:%d.%m.%Y}–{row['until']:%d.%m.%Y}"))
    gaps = [note(data['reason'])] if data['reason'] else []
    if value is None and not gaps:
        gaps.append(note('По запросу нет этого показателя за выбранный период.'))
    return ExplainResponse(label=label, unit=unit, value=Decimal(value) if value is not None else None,
                           period=body.period, freshness=notes, gaps=gaps)
