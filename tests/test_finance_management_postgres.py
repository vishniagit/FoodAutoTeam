"""Native locking and immutable management planning revisions."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session
from apps.api.pnl_schemas import PnlBudgetSave,PnlBudgetApprove,PnlForecastSave
from apps.api.services import pnl,pnl_management
from test_postgres import postgres
from test_pnl_postgres import body


def test_forecast_cas_and_baseline_survive_concurrent_edits(postgres):
    user={'id':'manager','tenant_id':'management','roles':['head']};month='2020-09'
    with Session(postgres) as db:
        pnl.save(db,user,month,body(pnl.report(db,user,month),'100.00'))
        pnl.save_budget(db,user,month,PnlBudgetSave(budget_version=0,lines=[{'code':'sales','amount':'200.00'}]))
        pnl_management.approve_budget(db,user,month,PnlBudgetApprove(budget_version=1,reason='Утверждённый план'))
        proof=pnl.report(db,user,month)['forecast']['current_source_proof'];db.commit()
    def forecast(value):
        with Session(postgres) as db:
            try:
                result=pnl_management.save_forecast(db,user,month,PnlForecastSave(version=0,source_proof=proof,lines=[{'code':'sales','amount':value}],reason='Новый прогноз'))
                db.commit();return result
            except HTTPException as exc:
                db.rollback();assert exc.status_code==409;return None
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(forecast,['250.00','300.00']))
    assert sum(r is not None for r in results)==1
    with Session(postgres) as db:
        result=pnl.report(db,user,month)
        assert result['budget']['approved']['lines']['sales']=='200.00'
        assert result['forecast']['version']==1
    for table in ('pnl_changes','pnl_plan_revisions'):
        with pytest.raises(Exception):
            with postgres.begin() as db:db.execute(text('UPDATE '+table+" SET created_by='tampered'"))
