"""The contributing checks and deductions from the same calculation as the card."""
from .. import card_audit
from .common import bad, gap, keys, response, term


def explain(db, user, body, settings):
    keys(body, ('sku',))
    sku = body.filters.get('sku')
    days = (body.period.until - body.period.since).days + 1
    if (not isinstance(sku, str) or not sku or body.path or body.compare is not None
            or body.metric not in ('score', 'impact_rub') or not 1 <= days <= 90):
        bad()
    result = card_audit.audit_sku(db, user, sku, body.period)
    summary = result['summary']
    metric = body.metric
    if metric == 'impact_rub':
        if not result['finance_visible']:
            return response(body, 'Деньги под риском', '₽', None, hidden=True,
                            gaps=[gap('Доступно ролям с правом просмотра финансов.')])
        rows = [dict(key=f'{item["provider"]}:{item["code"]}', label=f'{item["provider"].upper()} · {item["title"]}',
                     value=item['impact_rub'], source=item['evidence'][0]['source'], href=item['fix']['href'], unit='₽')
                for item in result['items'] if item['impact_rub'] is not None]
        return response(body, 'Деньги под риском', '₽', summary[metric], gaps=[gap(result['money_formula'])],
                        formula=[term('Сумма оценок по проверкам', summary[metric], unit='₽')],
                        rows=dict(items=rows, total=len(rows)))
    formula, rows = [], []
    if summary['score'] is not None:
        formula = [term('Начальная оценка', 100, unit='б.')]
        for group, label in card_audit.GROUPS.items():
            penalty = summary['penalties'][group]
            if not penalty:
                continue
            item = max((row for row in result['items'] if row['group'] == group),
                       key=lambda row: card_audit.PENALTIES[row['status']])
            formula.append(term(f'{label} · {item["title"]}', penalty, '−', 'б.'))
            rows.append(dict(key=group, label=item['title'], value=-penalty, source=label,
                             href=item['fix']['href'], unit='б.'))
    configured = summary['checked'] + summary['no_data']
    gaps = [gap(result['score_formula']),
            gap(f'Проверено {summary["checked"]} из {configured}. Без данных: {summary["no_data"]}.')]
    if summary['not_configured']:
        gaps.append(gap(f'Не настроено: {summary["not_configured"]}.'))
        gaps.extend(gap(f'{item["provider"].upper()} · {item["title"]}. {item["detail"]}', item['fix']['href'])
                    for item in result['items'] if item['status'] == 'not_configured')
    return response(body, 'Оценка аудита', 'б.', summary['score'], formula=formula, gaps=gaps,
                    rows=dict(items=rows, total=len(rows)))
