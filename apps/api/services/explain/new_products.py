"""Quote cost, committee scoring and launch estimate explanations."""
from fastapi import HTTPException

from ...security import permissions
from .. import attention_rules as rules, committee_launch, committee_meetings, committee_views, supplier_offer_comparison
from ..operations import money
from .common import bad, decimal, gap, keys, link, term
from .drill import choose, entry, financial, hidden, identity, note, path_response

LABELS = {'tco_batch': ('TCO партии', '₽'), 'tco_unit': ('TCO за единицу', '₽'),
          'margin_pct': ('Маржа идеи', '%'), 'score': ('Итоговая оценка комитета', 'из 100'),
          'limit': ('Смета запуска', '₽'), 'actual': ('Оплачено по смете', '₽'),
          'committed': ('Обязательства по смете', '₽'), 'excess': ('Перерасход сметы', '₽')}
COSTS = {'goods': 'Стоимость партии с учётом курса и НДС', 'delivery': 'Доставка', 'duties': 'Пошлины',
         'taxes': 'Налоги', 'certification': 'Сертификация', 'one_off': 'Разовые затраты'}


def comparison_attention(db, user, data):
    if not data.finance_visible:
        return data
    settings = rules.read(db, user)
    for row in data.candidates:
        if row.economics is not None:
            row.attention = quote_attention(settings, row.economics)
    return data


def quote_attention(settings, economics):
    target = economics.min_margin_pct
    if target is None:
        target = rules.margin_target(settings)
    return rules.evaluate(settings, 'profit', economics.margin_pct, target=target)


def budget_attention(settings, row):
    limit = decimal(row['limit'])
    actual = decimal(row['actual'])
    if limit is not None and limit > 0:
        exposure = limit + decimal(row['excess']) if row['excess'] is not None else actual
        return rules.evaluate(settings, 'budget', 100 * exposure / limit if exposure is not None else None)
    if limit == 0 and row['excess'] is not None:
        # Any positive spending against a zero limit exceeds the estimate.
        return rules.evaluate(settings, 'budget', 101)
    return None


def explain(db, user, body, settings):
    keys(body, {'view', 'identity', 'candidate', 'article'})
    view = choose(body, 'view', {'quote', 'score', 'launch'}, 'quote')
    metric = body.metric
    allowed = {'quote': {'tco_batch', 'tco_unit', 'margin_pct'}, 'score': {'score'},
               'launch': {'limit', 'actual', 'committed', 'excess'}}
    if metric not in allowed[view]:
        bad()
    label, unit = LABELS[metric]
    object_id = identity(body, 'identity', required=True)
    if view == 'quote':
        return quote(db, user, body, settings, object_id, label, unit)
    if 'committee.read' not in permissions(user):
        raise HTTPException(403, 'Недостаточно прав')
    if view == 'score':
        return scoring(db, user, body, object_id, label, unit)
    return launch(db, user, body, settings, object_id, label, unit)


def quote(db, user, body, settings, object_id, label, unit):
    result = supplier_offer_comparison.comparison(db, user, object_id)
    if not result.finance_visible:
        return hidden(body, label, unit)
    selected = identity(body, 'candidate', required=True)
    candidate = next((row for row in result.candidates if row.candidate_id == selected), None)
    if not candidate:
        raise HTTPException(404, 'Поставщик не найден')
    from ..supplier_idea_offers import brief_and_idea
    _, idea = brief_and_idea(db, user, object_id, comparison=True)
    href = link('/new-products', kind='idea', selected=idea.id)
    economics = candidate.economics
    value = getattr(economics, body.metric) if economics else None
    records, formula, reasons = [], [], []
    if economics:
        reason_list = economics.reasons if value is None else []
        reasons.extend(gap(reason, href) for reason in reason_list)
        parts = economics._tco_parts
        if parts and body.metric.startswith('tco_'):
            divisor = result.target.units if body.metric == 'tco_unit' else 1
            for key, amount in parts.items():
                component = money(amount / divisor)
                formula.append(term(COSTS[key], component))
                records.append(entry([(object_id, 'Техническое задание'), (selected, candidate.name)],
                    f'{candidate._offer_id}:{key}', COSTS[key], component, 'Подтверждённое КП',
                    href=href, day=economics.rate_on))
            adjustment = value - sum(part.value for part in formula)
            if adjustment:
                formula.append(term('Округление до копеек', adjustment))
                records.append(entry([(object_id, 'Техническое задание'), (selected, candidate.name)],
                    'rounding', 'Округление до копеек', adjustment, 'Подтверждённое КП'))
    if not reasons and value is None and candidate.reason:
        reasons.append(gap(candidate.reason, href))
    return path_response(body, label, unit, ('idea', 'supplier'), records, value=value, href=href,
        formula=lambda *_: formula or [term(label, value)], warning=quote_attention(settings, economics) if economics else None,
        gaps=reasons, notes=[note(f'КП · версия {candidate.offer_revision}', href)] if candidate.offer_revision else [])


def scoring(db, user, body, object_id, label, unit):
    item, meeting = committee_meetings.item_access(db, user, object_id)
    view = committee_views.item_view(db, user, item, meeting)
    if not financial(user):
        return hidden(body, label, unit)
    records = []
    weights = (view['policy'] or {}).get('weights', {})
    by_criterion = committee_meetings.score_rows(db, item)
    href = link('/new-products', tab='committee', item=item.id)
    for key, weight in weights.items():
        source = by_criterion.get(key)
        score = decimal(source.evidence['score']) if source else None
        contribution = decimal(weight) * score / 5 if score is not None else None
        records.append(entry([(view['idea_id'], view['title']), (key, CRITERIA.get(key, key))],
            source.id if source else key, CRITERIA.get(key, key), contribution,
            'Оценка по критерию', href=href, basis={'weight': weight, 'score': score}))
    def formula(group, value, depth):
        return [term(f'{row.row.label}: вес {row.basis["weight"]} × оценка {row.basis["score"]} / 5', row.row.value)
                for row in group if row.basis['score'] is not None]
    return path_response(body, label, unit, ('idea', 'criterion'), records, value=view['score'], formula=formula,
        href=href, gaps=[gap('Оценки есть не по всем критериям', href)] if view['score'] is None else [],
        notes=[note('Зафиксированные веса и оценки комитета', href)])


CRITERIA = {'margin': 'Маржа', 'demand': 'Спрос', 'production': 'Производство',
            'supply': 'Поставщик', 'risks': 'Риски', 'packaging': 'Упаковка', 'fit': 'Соответствие ассортименту'}


def launch(db, user, body, settings, object_id, label, unit):
    plan, item = committee_launch.accessible(db, user, object_id)
    if not (financial(user) or 'launch_budget.amounts.read' in permissions(user)):
        return hidden(body, label, unit)
    view = committee_launch.view(db, user, plan, item)
    budget = view['budget']
    if budget is None:
        return hidden(body, label, unit)
    article = identity(body, 'article')
    href = committee_launch.href(plan.id)
    records = []
    for line in budget['lines']:
        key = line['article']
        if article and article != key:
            continue
        coordinates = [(plan.idea_id, 'План запуска'), (key, line['label'])]
        warning = budget_attention(settings, line)
        field = body.metric
        source_rows = budget['expenses'] if field == 'actual' else budget['orders'] if field == 'committed' else []
        if field == 'limit':
            records.append(entry(coordinates, f'{plan.id}:{key}', line['label'], line[field],
                f'Смета · версия {budget["estimate_version"]}', href=href, attention=warning))
            continue
        parts = [row for row in source_rows if row['article'] == key]
        for row in parts:
            records.append(entry(coordinates, row['id'], line['label'], row['amount'],
                'Журнал расходов' if field == 'actual' else 'Заказ поставщику',
                day=row['day'], href=row['href'], attention=warning))
        amount = decimal(line[field])
        remaining = amount - sum(decimal(row['amount']) for row in parts) if amount is not None else None
        if remaining or not parts:
            records.append(entry(coordinates, f'{plan.id}:{key}', line['label'], remaining, 'Смета запуска',
                href=href, attention=warning))
    if article and not records:
        raise HTTPException(404, 'Статья сметы не найдена')
    return path_response(body, label, unit, ('idea', 'article'), records, href=href,
        notes=[note('Смета, заказы поставщикам и журнал расходов', href, budget['confirmed_at'])])
