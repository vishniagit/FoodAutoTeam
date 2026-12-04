from ...security import effective_roles
from ...services.platform_read_session import read_session
"""Finance screens use the core's payroll boundary, CAS and transaction audit."""
import json
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select

from ...security import db_session, require
from ...pnl_schemas import PnlTransition, PnlArticleCreate, PnlArticleUpdate
from ...opex_models import CashImport
from ...services import platform_finance as view, pnl, finance_sources, cash_rules, product_economics, pnl_articles, finance_new_articles
from ...domains import cash_ledger as ledger_api
from ...domains.pnl import persist
from ...services.platform_ops_cache import cached
from ...services.platform_finance_cache import finance_cached
from ...services import attention_rules, platform_snapshots
from . import ops_schemas as s
from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-finance'], dependencies=[Depends(private_response), Depends(whole_assortment)])


from .insights_schemas import ChannelMargins


@router.get('/finance/channels', response_model=ChannelMargins)
def channels(period: str = Query('30d', max_length=32), provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all',
             user=Depends(require('finance.read')), db=Depends(db_session)):
    from ...services import insight_analyses, platform_core
    window = platform_core.period(period, db, user)
    return dict(period=window, items=insight_analyses.margins(db, user, window, provider))


@router.get('/finance/dictionary', response_model=s.FinanceDictionary)
def dictionary(user=Depends(require('finance.read')), db=Depends(db_session)):
    return ledger_api.dictionary(user, db)


@router.get('/finance/imports', response_model=s.Items)
def imports(user=Depends(require('finance.read')), db=Depends(db_session)):
    result = ledger_api.imports(user, db)
    ids = [item['id'] for item in result['items']]
    dates = dict(db.execute(select(CashImport.id, CashImport.created_at).where(
        CashImport.tenant_id == user['tenant_id'], CashImport.id.in_(ids))).all())
    for item in result['items']:
        item['created_at'] = dates[item['id']]
    return jsonable_encoder(result)


@router.get('/pnl', response_model=s.PnlScreen)
def screen(months: str = Query(min_length=7, max_length=95), fresh: bool = False, user=Depends(require('finance.read')), db=Depends(read_session)):
    return attention_rules.annotate_pnl(db, user, view.screen(db, user, months, snapshots=not fresh))


@router.put('/pnl/{month}/manual/{code}', response_model=s.PnlMonth)
def manual(month: str, code: str, body: s.ManualInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: view.manual(db, user, month, code, body))


@router.put('/pnl/{month}/articles', response_model=s.PnlMonth)
def month_articles(month: str, body: s.CustomArticlesInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    """Own P&L articles of a month: amount, «дополнительно» or «в том числе», basis."""
    return persist(db, lambda: view.custom_articles(db, user, month, body))


@router.get('/pnl/articles', response_model=s.Data)
def pnl_articles_catalog(user=Depends(require('finance.read')), db=Depends(db_session)):
    """Catalog of own P&L articles and the main lines they can belong to."""
    return pnl_articles.catalog(db, user)


@router.post('/pnl/articles', response_model=s.Data)
def pnl_article_create(body: PnlArticleCreate, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: pnl_articles.create(db, user, body))


@router.patch('/pnl/articles/{identity}', response_model=s.Data)
def pnl_article_update(identity: str, body: PnlArticleUpdate, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: pnl_articles.update(db, user, identity, body))


@router.get('/finance/rules/unknown', response_model=s.Items)
def unknown_articles(source_id: str | None = Query(None, max_length=64), user=Depends(require('finance.read')), db=Depends(db_session)):
    """Article names from linked workbooks the platform does not know yet, with a suggestion."""
    return jsonable_encoder({'items': finance_new_articles.unknown(db, user, source_id)})


@router.get('/pnl/{month}/close', response_model=s.CloseScreen)
def close_checklist(month: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return finance_cached(db, user, 'pnl-close', lambda: view.closing(view.source_month(db, user, month)), month)


@router.post('/pnl/{month}/close', response_model=s.CloseScreen)
def close(month: str, body: PnlTransition, user=Depends(require('finance.write')), db=Depends(db_session)):
    if 'head' not in effective_roles(user):
        raise HTTPException(403, 'Закрытие месяца доступно только руководителю')
    return persist(db, lambda: view.closing(pnl.transition(db, user, month, body, 'close')))


@router.get('/expenses', response_model=s.Expenses)
def expenses(period: str, category: str | None = Query(None, max_length=60), review: bool | None = None,
             offset: int = Query(0, ge=0, le=100000), limit: int = Query(50, ge=1, le=100),
             q: str = Query('', max_length=200), kind: str = Query('', max_length=30), direction: Literal['in','out',''] = 'out',
             pnl_code: str = Query('', max_length=60), user=Depends(require('finance.read')), db=Depends(db_session)):
    return view.expenses(db, user, period, category, review, offset, limit, q, kind, direction, pnl_code)


@router.patch('/expenses/{identity}', response_model=s.Expense)
def edit(identity: str, body: s.ExpensePatch, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: view.edit_expense(db, user, identity, body))


@router.get('/expenses/{identity}/history', response_model=s.Items)
def expense_history(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return jsonable_encoder(ledger_api.history(identity, user, db))


@router.get('/finance/rules', response_model=s.Items)
def rules(user=Depends(require('finance.read')), db=Depends(db_session)):
    return ledger_api.rules(user, db)


@router.post('/finance/rules/preview', response_model=s.Data)
def rule_preview(body: ledger_api.LabelRule, user=Depends(require('finance.write')), db=Depends(db_session)):
    return cash_rules.preview(db, user, **ledger_api.label_values(body))


@router.put('/finance/rules', response_model=s.Data)
def save_rule(body: ledger_api.LabelRule, user=Depends(require('finance.write')), db=Depends(db_session)):
    return ledger_api.label_rule(body, user, db)


@router.get('/finance/sources', response_model=s.Items)
def sources(user=Depends(require('finance.read')), db=Depends(db_session)):
    return jsonable_encoder(finance_sources.list_sources(db, user))


@router.get('/finance/sources/{identity}/history', response_model=s.SourceHistory)
def source_history(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return view.source_history(db, user, identity)


@router.get('/finance/structure', response_model=s.Structure)
def structure(period: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    params = {'month': period}
    snapshot = platform_snapshots.read(db, user, 'expense_structure', params,
                                     lambda: platform_snapshots.compute(db, user, 'expense_structure', params))
    return {**json.loads(snapshot['response_json']),
            'computed_at': snapshot['computed_at'], 'refreshing': snapshot['refreshing']}


@router.get('/finance/unit', response_model=s.UnitScreen)
def unit(month: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    sources = platform_snapshots.read(db, user, 'product_economics', {'month': month},
                                     lambda: product_economics.sources(db, user, month))
    scenarios = product_economics.listing(db, user, month, live_sources=sources)
    # The full historical ledger is evidence for server-side calculations;
    # the grid needs the totals, source identifiers and CAS hash only.
    sources = jsonable_encoder(sources)
    from ...services.unit_sync_view import enrich
    sources = enrich(db, user, month, sources)
    from ...services.explain.secondary_finance import annotate_unit
    annotate_unit(db, user, sources, scenarios)
    attention_rules.annotate_unit(db, user, sources['items'])
    for item in sources['items']:
        source = item.get('source', {})
        if isinstance(source.get('finance'), dict):
            source['finance'] = {k: v for k, v in source['finance'].items()
                                 if k in {'units', 'revenue', 'fees', 'payout', 'profit', 'margin', 'expense_groups'}}
        source.pop('finance_job_ids', None)
        source.pop('cost_versions', None)
        source.pop('settings', None)
    return jsonable_encoder({'month': month, 'sources': sources, 'scenarios': scenarios,
                            'computed_at': sources['computed_at'], 'refreshing': sources['refreshing']})


@router.get('/finance/payouts', response_model=s.Payouts)
def payouts(user=Depends(require('finance.read')), db=Depends(db_session)):
    return finance_cached(db, user, 'payouts', lambda: view.payouts(db, user))


@router.get('/costs', response_model=s.Costs)
def costs(user=Depends(require('finance.read')), db=Depends(db_session)):
    return cached(db, user, 'costs', lambda: jsonable_encoder(view.costs(db, user)))


@router.post('/pnl/{month}/reopen', response_model=s.CloseScreen)
def reopen(month: str, body: PnlTransition, user=Depends(require('finance.write')), db=Depends(db_session)):
    if 'head' not in effective_roles(user):
        raise HTTPException(403,'Корректировку открывает руководитель')
    return persist(db,lambda: view.closing(pnl.transition(db,user,month,body,'reopen')))


@router.post('/pnl/{month}/recalculate-sales', response_model=s.CloseScreen)
def recalculate_sales(month: str, user=Depends(require('finance.write')), db=Depends(db_session)):
    """Recalculate from stored realization reports."""
    from ...services import pnl_sources

    if 'head' not in effective_roles(user):
        raise HTTPException(403, 'Пересчитать закрытие может руководитель')
    return persist(db, lambda: view.closing(pnl_sources.recalculate_sales(db, user, month)))
