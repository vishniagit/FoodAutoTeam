"""Native P&L form locking and immutable closed slices in a disposable schema."""
from concurrent.futures import ThreadPoolExecutor
from fastapi import HTTPException
import pytest
from sqlalchemy import select,func,text
from sqlalchemy.orm import Session
from apps.api.pnl_models import PnlManualLine,PnlRevision
from apps.api.pnl_schemas import PnlSave,PnlTransition
from apps.api.services import pnl
from test_postgres import postgres


def body(report,amount):
    return PnlSave(version=report['version'],source_hash=report['source_hash'],settings={**report['settings'],'tax_regime':'Fixture regime','vat_status':'not_payer','business_expenses_confirmed':True,'delivery_treatment':'included_in_cogs','self_buyouts':'as_source'},lines=[{'code':code,'mode':'replace','amount':amount if code=='sales' else '0.00','source_note':'Native evidence','verified':True} for code in pnl.LABELS])


def test_native_pnl_save_race_and_frozen_revision(postgres):
    user={'id':'test','tenant_id':'native','roles':['head']};month='2020-09'
    with Session(postgres) as db:
        report=pnl.save(db,user,month,body(pnl.report(db,user,month),'100.00'));db.commit()
    def edit(amount):
        with Session(postgres) as db:
            try:result=pnl.save(db,user,month,body(report,amount));db.commit();return result
            except HTTPException as error:db.rollback();assert error.status_code==409;return None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(edit,['200.00','300.00']))
    assert sum(result is not None for result in results)==1
    with Session(postgres) as db:
        current=pnl.report(db,user,month)
        assert db.scalar(select(func.count()).select_from(PnlManualLine))==len(pnl.LABELS)
        closed=pnl.transition(db,user,month,PnlTransition(version=current['version'],source_hash=current['source_hash'],reason='Native close'),'close');db.commit()
        assert closed['status']=='closed' and closed['history_count']==1
        assert next(r for r in closed['totals'] if r['key']=='net_profit')['amount'] in ('200.00','300.00')
    with pytest.raises(Exception):
        with postgres.begin() as db:db.execute(text("UPDATE pnl_revisions SET reason='forbidden'"))


def test_native_custom_catalog_and_month_races_are_atomic(postgres):
    from apps.api.services import pnl_articles
    from apps.api.pnl_schemas import PnlArticleCreate,PnlArticleUpdate
    from apps.api.pnl_models import PnlCustomLine
    user={'id':'test','tenant_id':'native','roles':['head']};month='2020-09'
    with Session(postgres) as db:
        report=pnl.save(db,user,month,body(pnl.report(db,user,month),'100.00'))
        article=pnl_articles.create(db,user,PnlArticleCreate(name='Custom expense',parent_code='company_opex'));db.commit()
    def rename(name):
        with Session(postgres) as db:
            try:result=pnl_articles.update(db,user,article['id'],PnlArticleUpdate(version=1,name=name,active=True));db.commit();return result
            except HTTPException as error:db.rollback();assert error.status_code==409;return None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(rename,['First','Second']))
    assert sum(result is not None for result in results)==1
    article=next(result for result in results if result)
    def attach(amount):
        request=body(report,'100.00').model_copy(update={'lines':[]})
        request=PnlSave(**{**request.model_dump(),'custom_articles':[{'article_id':article['id'],'catalog_version':article['version'],'effect':'additional','amount':amount,'source_note':'Native evidence','verified':True,'source_proof':next(r for r in report['rows'] if r['code']=='company_opex')['source_proof']}]})
        with Session(postgres) as db:
            try:result=pnl.save(db,user,month,request);db.commit();return result
            except HTTPException as error:db.rollback();assert error.status_code==409;return None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(attach,['20.01','30.02']))
    assert sum(result is not None for result in results)==1
    with Session(postgres) as db:
        current=pnl.report(db,user,month)
        assert db.scalar(select(func.count()).select_from(PnlCustomLine))==1
        assert current['can_close']
        assert next(t for t in current['totals'] if t['key']=='net_profit')['amount'] in ('79.99','69.98')
        frozen=pnl.transition(db,user,month,PnlTransition(version=current['version'],source_hash=current['source_hash'],reason='Close custom'),'close');db.commit()
        assert any(r.get('custom') for r in frozen['rows'])


def test_native_plan_race_split_and_period(postgres):
    from decimal import Decimal
    from sqlalchemy.exc import IntegrityError
    from apps.api.pnl_models import PnlBudgetLine
    from apps.api.pnl_schemas import PnlBudgetSave
    user={'id':'test','tenant_id':'native','roles':['head']};month='2020-09'
    with Session(postgres) as db:
        pnl.save(db,user,month,body(pnl.report(db,user,month),'100.00'));db.commit()
    def plan(amount):
        with Session(postgres) as db:
            try:result=pnl.save_budget(db,user,month,PnlBudgetSave(budget_version=0,lines=[{'code':'sales','amount':amount}]));db.commit();return result
            except (HTTPException,IntegrityError) as error:
                db.rollback();assert getattr(error,'status_code',409)==409;return None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(plan,['150.00','250.00']))
    assert sum(result is not None for result in results)==1
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(PnlBudgetLine))==1
        current=pnl.report(db,user,month)
        assert current['budget']['version']==1 and next(t for t in current['totals'] if t['key']=='net_revenue')['plan'] in ('150.00','250.00')
        period=pnl.period(db,user,'2020-08','2020-09')
        assert [m['month'] for m in period['months']]==['2020-08','2020-09'] and period['total']['rows']['sales']['draft_amount']=='100.00'
        # Without marketplace accounts nothing can be split; the line stays unallocated.
        assert current['channels']['accounts']==[] and Decimal(next(r for r in current['rows'] if r['code']=='sales')['amount'])==Decimal('100.00')
