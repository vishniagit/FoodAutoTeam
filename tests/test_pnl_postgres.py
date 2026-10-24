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
