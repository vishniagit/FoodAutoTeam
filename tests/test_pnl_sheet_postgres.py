"""Native transaction races use owned disposable PostgreSQL schemas only."""
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from fastapi import Response,HTTPException
from sqlalchemy import select,func,text
from sqlalchemy.orm import Session
from test_postgres import postgres
from test_pnl_postgres import body as monthly_body
from apps.api.domains.pnl_sheet import Save,save as endpoint
from apps.api.services import pnl,pnl_sheet
from apps.api.pnl_models import PnlMonth,PnlChange
from apps.api.calculation_models import CalculationRecord

USER={'id':'native-sheet-writer','tenant_id':'native-sheet','roles':['head'],'demo':False}


def batch(engine):
    with Session(engine) as db:
        entries=[{'month':month,**monthly_body(pnl.report(db,USER,month),'123.45').model_dump(mode='json')} for month in ('2020-08','2020-09')]
    return Save(request_key=uuid4(),reason='Native document review',mode='actual',months=entries)


def test_same_request_race_commits_two_months_once_and_replays(postgres):
    request=batch(postgres)
    def attempt(_):
        with Session(postgres) as db:return endpoint(request,Response(),USER,db)
    with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(attempt,range(2)))
    assert all(r['request_key']==str(request.request_key) for r in result)
    assert sorted(r['replayed'] for r in result)==[False,True]
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(PnlMonth))==2
        assert db.scalar(select(func.count()).select_from(PnlChange))==2
        assert db.scalar(select(func.count()).select_from(CalculationRecord))==1
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as connection:connection.execute(text("UPDATE calculation_records SET kind='changed'"))


def test_competing_drafts_have_one_atomic_winner(postgres):
    original=batch(postgres)
    def attempt(index):
        values=original.model_dump(mode='json');values['request_key']=str(uuid4())
        values['months'][0]['lines'][0]['amount']='100.00' if index else '200.00'
        with Session(postgres) as db:
            try:result=endpoint(Save.model_validate(values),Response(),USER,db);return result['changed_cells']>0
            except HTTPException as error:return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(attempt,range(2)))
    assert sorted(result,key=str)==sorted([True,409],key=str)
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(PnlChange))==2
        assert db.scalar(select(func.count()).select_from(CalculationRecord))==1


def test_native_later_conflict_leaves_no_partial_book_or_history(postgres):
    request=batch(postgres);request.months[1]['source_hash']='0'*64
    with Session(postgres) as db:
        with pytest.raises(HTTPException) as error:endpoint(request,Response(),USER,db)
        assert error.value.status_code==409
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(PnlMonth))==0
        assert db.scalar(select(func.count()).select_from(PnlChange))==0
        assert db.scalar(select(func.count()).select_from(CalculationRecord))==0
