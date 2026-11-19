"""Freeze the current IR23 report and the team's reviewed sources."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_CEILING
from statistics import median, quantiles

from sqlalchemy import and_, func, select

from ..ai_job_models import IdeaResearchRun
from ..committee_models import CommitteeSnapshot
from ..committee_schemas import FinanceReview, MarketReview
from ..marketplace_analytics_models import MarketplaceStockDay
from ..models import SKU, now
from ..report_models import BITS, FactSKUDay
from ..security import permissions
from .committee_common import get, invalid, rows, stale
from .idea_market_research import MarketReport, redact, totals
from .operations import unit_economics
from .sla import utc
from .sku_launch import digest


def current_research(db, idea):
    return db.scalar(rows(IdeaResearchRun, idea.tenant_id).where(
        IdeaResearchRun.idea_id == idea.id, IdeaResearchRun.idea_version == idea.version,
        IdeaResearchRun.status == 'done', IdeaResearchRun.report.is_not(None)
    ).order_by(IdeaResearchRun.finished_at.desc().nulls_last(), IdeaResearchRun.created_at.desc(),
               IdeaResearchRun.id.desc()).limit(1))


def review_view(review, show=True, finance=False):
    if not review:
        return None
    return {'author': review['author'], 'recorded_at': review['recorded_at'],
            'conclusion': review['conclusion'] if show else None,
            'confirmed': review.get('confirmed') if finance else None,
            'critical_blocker': review.get('critical_blocker')}


def research_report(run):
    if run is None or not run.report:
        invalid('Нет успешного отчёта IR23 по текущей версии идеи')
    payload = {key: run.report[key] for key in MarketReport.model_fields if key in run.report}
    from pydantic import ValidationError
    try:
        report = MarketReport.model_validate(payload).model_dump(mode='json')
    except ValidationError:
        invalid('Отчёт IR23 неполный или имеет неподдерживаемую схему')
    report['totals'] = totals(report)
    return report


def research_unchanged(db, idea, snapshot):
    current = current_research(db, idea)
    return idea.version == snapshot.idea_version and current is not None and current.id == snapshot.research_ref


def expense_scenarios(review):
    result = []
    for scenario in review.scenarios:
        data = scenario.model_dump(mode='json')
        expenses = (scenario.purchase + scenario.packaging + scenario.delivery + scenario.marketplace_fees
                    + scenario.ads + scenario.returns + scenario.tax)
        calc = unit_economics(scenario.seller_revenue, expenses, Decimal(0))
        margin = Decimal(calc['profit'])
        units = None
        reason = None
        if margin <= 0:
            reason = 'Не достигается: маржинальный доход неположительный'
        elif scenario.fixed_cost is None:
            reason = 'Нет данных: фиксированные затраты не указаны'
        else:
            units = int((scenario.fixed_cost / margin).to_integral_value(rounding=ROUND_CEILING))
        result.append({**data, 'margin_rub': calc['profit'], 'margin_pct': calc['margin_pct'],
                       'break_even_units': units, 'break_even_reason': reason})
    return result


def forecast(db, idea, market):
    end = now().date() - timedelta(days=1)
    start = end - timedelta(days=55)
    grouped = defaultdict(list)
    analogs = []
    stock = MarketplaceStockDay
    facts = FactSKUDay
    for entry in market.analogs:
        sku = get(db, SKU, idea.tenant_id, entry.sku_id)
        source = (select(stock.day, stock.account_id, stock.offer_key, stock.stock_end)
                  .where(stock.tenant_id == idea.tenant_id, stock.sku_id == sku.id,
                         stock.provider == entry.channel, stock.day.between(start, end),
                         stock.in_stock.is_(True), stock.stock_end > 0).subquery())
        matches = and_(source.c.day == facts.day, source.c.account_id == facts.account_id,
                       source.c.offer_key == facts.offer)
        daily = list(db.execute(select(facts.day, func.sum(facts.units)).join(source, matches)
                                .where(facts.tenant_id == idea.tenant_id, facts.sku_id == sku.id,
                                       facts.provider == entry.channel, facts.grain == 'offer', facts.units.is_not(None),
                                       facts.complete_mask.op('&')(BITS['units']) != 0)
                                .group_by(facts.day)))
        center = float(median(units for _, units in daily)) if len(daily) >= 14 else None
        if center is not None and center >= 0:
            grouped[entry.channel].append(center)
        latest_stock_day = db.scalar(select(func.max(stock.day)).where(
            stock.tenant_id == idea.tenant_id, stock.sku_id == sku.id, stock.provider == entry.channel,
            stock.day.between(start, end)))
        available = db.scalar(select(func.sum(stock.stock_end)).where(
            stock.tenant_id == idea.tenant_id, stock.sku_id == sku.id, stock.provider == entry.channel,
            stock.day == latest_stock_day)) if latest_stock_day else None
        analogs.append({**entry.model_dump(mode='json'), 'name': sku.name, 'covered_days': len(daily),
                        'median_daily': center, 'days_of_stock': round(available / center, 2)
                        if available is not None and center and center > 0 else None})
    projections = {}
    for channel, values in grouped.items():
        if len(values) >= 3 and market.season_start_factor and market.forecast_basis:
            q1, _, q3 = quantiles(values, n=4, method='inclusive')
            for days in (30, 60, 90):
                projections[f'{channel}:{days}'] = [
                    round(daily * days * float(market.season_start_factor)) for daily in (q1, median(values), q3)
                ]
    return {'start': start.isoformat(), 'end': end.isoformat(), 'analogs': analogs, 'projections': projections,
            'reason': None if projections else 'Нет данных: по каналу нужны три аналога с 14 днями покрытия и согласованная поправка',
            'manual': market.manual_forecast, 'basis': market.forecast_basis}


def build(db, idea, case, run):
    market_data = case.reviews.get('market')
    finance_data = case.reviews.get('finance')
    if not market_data or not finance_data:
        invalid('Нужны заключения аналитика и финансов')
    if {market_data['research_ref'], finance_data['research_ref']} != {run.id}:
        stale('Исследование обновилось. Подтвердите новые материалы')
    market = MarketReview.model_validate({k: v for k, v in market_data.items() if k in MarketReview.model_fields})
    finance = FinanceReview.model_validate({k: v for k, v in finance_data.items() if k in FinanceReview.model_fields})
    report = research_report(run)
    shelf = report['shelf_price']
    verified_prices = bool(shelf and shelf['source_urls'] and any(
        row['price_rub'] is not None and row['weight'] and row['source_url'] for row in report['competitors']))
    if not ((market.price_verified and verified_prices) or market.category_exception):
        invalid('Подтвердите цены и фасовки со ссылками или обоснуйте исключение для новой категории')
    if market.critical_blocker:
        invalid('Аналитик отметил критическое препятствие')
    scenarios = expense_scenarios(finance)
    base = [s for s in scenarios if s['scenario'] == 'base']
    if not finance.confirmed or not base or any(Decimal(s['margin_pct']) < idea.min_margin_pct for s in base):
        invalid('Нужно подтверждение финансов и базовая маржа не ниже порога идеи по каждому заявленному каналу')
    content = {
        'title': idea.title, 'concept': idea.concept, 'category': idea.category, 'audience': idea.audience,
        'research_at': utc(run.finished_at or run.created_at).isoformat(), 'report': report,
        'run_finance': run.finance, 'finance_numbers': run.finance_numbers,
        'sources': [p['url'] for p in (run.sources or report['opened_pages']) if p.get('url')],
        'market_review': market_data, 'finance_review': finance_data,
        'forecast': forecast(db, idea, market), 'scenarios': scenarios,
        'idea_economics': {'price': str(idea.price), 'cost': str(idea.cost), 'fees_pct': str(idea.fees_pct),
                          'min_margin_pct': str(idea.min_margin_pct), **unit_economics(idea.price, idea.cost, idea.fees_pct)},
    }
    snapshot = CommitteeSnapshot(tenant_id=idea.tenant_id, case_id=case.id, idea_version=idea.version,
                                 research_ref=run.id, content_hash=digest(content), content=content)
    db.add(snapshot)
    db.flush()
    return snapshot


def shortlist(db, user, snapshot, idea_id):
    if not snapshot.shortlist_ref:
        return None
    from fastapi import HTTPException
    from ..domains.platform_v3.supplier_research import get_shortlist
    try:
        value = get_shortlist(snapshot.shortlist_ref, user, db)
    except HTTPException as error:
        if error.status_code != 404:
            raise
        return None
    ref = value.shortlist_ref
    if (ref.idea_id, ref.idea_version) != (idea_id, snapshot.idea_version):
        return None
    return value.model_dump(mode='json')


def bind_shortlist(db, user, snapshot, idea, policy_version):
    from .supplier_research import workspace
    ref = workspace(db, user, idea.id).shortlist_ref
    return freeze(db, snapshot, policy_version, shortlist_ref=ref.id if ref else snapshot.shortlist_ref)


def freeze(db, snapshot, policy_version, *, shortlist_ref=None):
    frozen = CommitteeSnapshot(tenant_id=snapshot.tenant_id, case_id=snapshot.case_id,
        idea_version=snapshot.idea_version, research_ref=snapshot.research_ref, shortlist_ref=shortlist_ref or snapshot.shortlist_ref,
        policy_version=policy_version, schema_version=snapshot.schema_version,
        content_hash=digest({'materials': snapshot.content_hash, 'shortlist_ref': shortlist_ref})
        if shortlist_ref and shortlist_ref != snapshot.shortlist_ref else snapshot.content_hash,
        content=snapshot.content)
    db.add(frozen)
    db.flush()
    return frozen


def market_projection(report):
    return {
        'market': report['market']['summary'], 'shelf_price': report['shelf_price'],
        'observations': [{k: row[k] for k in ('name', 'marketplace', 'price_rub', 'weight', 'source_url')}
                         for row in report['competitors']],
    }


def economics_projection(report):
    summary = report['totals']
    return {'lines': report['economics']['lines'],
            'totals': {key: summary[key] for key in ('price', 'line_rub', 'full_cost', 'margin_rub',
                                                    'margin_pct', 'break_even_price')}}


def review_preview(run, user):
    from fastapi import HTTPException
    try:
        report = research_report(run)
    except HTTPException as error:
        if error.status_code != 422:
            raise
        return None
    report = redact(report, run, user)
    return {**market_projection(report),
            'sources': [p['url'] for p in (run.sources or report['opened_pages']) if p.get('url')],
            'economics': economics_projection(report) if 'finance.read' in permissions(user) else None}


def project(snapshot, user):
    from types import SimpleNamespace
    data = snapshot.content
    financial = 'finance.read' in permissions(user)
    report = redact(data['report'], SimpleNamespace(finance=data['run_finance'], finance_numbers=data['finance_numbers']), user)
    market = data['market_review']
    return {
        'id': snapshot.id, 'schema_version': snapshot.schema_version, 'content_hash': snapshot.content_hash,
        'research_ref': snapshot.research_ref, 'research_at': data['research_at'], 'sources': data['sources'],
        'concept': data['concept'], 'category': data['category'], 'audience': data['audience'],
        **market_projection(report),
        'risks': [r['text'] for r in report['risks']] + ([market['risks']] if market['risks'] else []),
        'cannibalization': market['cannibalization'], 'packaging': market['packaging'],
        'conflict_disclosure': market['conflict_disclosure'],
        'market_review': review_view(market), 'finance_review': review_view(data['finance_review'], financial, True),
        'finance_hidden': not financial, 'idea_economics': data['idea_economics'] if financial else None,
        'ir23_economics': economics_projection(report) if financial else None,
        'scenarios': data['scenarios'] if financial else [], 'forecast': data['forecast'],
    }
