"""Independent native regression: cash changes while a spreadsheet awaits its lock."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from queue import Queue
from time import monotonic,sleep
from uuid import uuid4
from fastapi import HTTPException,Response
from sqlalchemy import event,func,select,text
from sqlalchemy.orm import Session
from test_postgres import postgres
from test_pnl_postgres import body as monthly_body
from apps.api.calculation_models import CalculationRecord
from apps.api.domains.pnl_sheet import Save,save as endpoint
from apps.api.opex_models import OpexEntry
from apps.api.pnl_models import PnlMonth
from apps.api.services import cash_ledger,pnl

USER={'id':'native-sheet-review','tenant_id':'native-sheet-review','roles':['head'],'demo':False}


def test_cash_commit_while_sheet_waits_invalidates_old_source_hash(postgres):
    with Session(postgres) as db:
        cash_ledger.seed(db,USER['tenant_id'])
        cash=OpexEntry(tenant_id=USER['tenant_id'],day=date(2020,9,2),period=date(2020,9,1),amount=100,
            kind='opex',category_code='rent',category='Synthetic rent',source={},created_by='synthetic')
        db.add(cash);db.commit();identity=cash.id
        current=pnl.report(db,USER,'2020-09')
        request=Save(request_key=uuid4(),reason='Native source review',months=[
            {'month':'2020-09',**monthly_body(current,'123.45').model_dump(mode='json')}])
    waiting=Queue()
    def observe(connection,cursor,statement,parameters,context,executemany):
        if 'pg_advisory' in statement:
            waiting.put(connection.connection.driver_connection.info.backend_pid)
    def save():
        with Session(postgres) as db:
            try:return endpoint(request,Response(),USER,db)
            except HTTPException as error:return error.status_code
    with Session(postgres) as holder:
        cash_ledger.ledger_lock(holder,USER['tenant_id'])
        holder.get(OpexEntry,identity).amount=200;holder.flush()
        event.listen(postgres,'before_cursor_execute',observe)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future=pool.submit(save)
                try:
                    pid=waiting.get(timeout=10);deadline=monotonic()+10;blocked=False
                    while monotonic()<deadline:
                        with postgres.connect() as monitor:
                            blocked=bool(monitor.scalar(text("SELECT EXISTS (SELECT 1 FROM pg_locks WHERE pid=:pid AND locktype='advisory' AND NOT granted)"),{'pid':pid}))
                        if blocked:break
                        sleep(.01)
                    assert blocked,'Sheet save did not wait for the independent cash transaction'
                    holder.commit()
                    result=future.result(timeout=15)
                finally:
                    # Always release the holder before the executor waits for its worker.
                    holder.rollback()
        finally:event.remove(postgres,'before_cursor_execute',observe)
    assert result==409,'A cash commit while waiting must reject the stale sheet sources'
    with Session(postgres) as db:
        assert db.get(OpexEntry,identity).amount==200
        assert db.scalar(select(func.count()).select_from(PnlMonth))==0
        assert db.scalar(select(func.count()).select_from(CalculationRecord))==0
