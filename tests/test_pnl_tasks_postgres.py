from concurrent.futures import ThreadPoolExecutor
from datetime import date
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.domains.cash_ledger import Operation
from apps.api.cash_split_schemas import CashSplit
from apps.api.services import cash_ledger, cash_splits


def test_concurrent_bank_split_is_atomic_and_import_still_matches(postgres):
    user={'id':'synthetic-owner','tenant_id':'split-native','roles':['admin'],'demo':False}
    with Session(postgres) as db:
        row=cash_ledger.write(db,user,Operation(id=uuid4(),paid_on=date(2026,10,3),period=date(2026,10,1),amount='1000000',account='manual',direction='in',kind='financing',category_code='financing'),
            source_entry={'source_key':'a'*64,'source':{'document':'synthetic'}})
        db.commit();identity=row.id
    def attempt(_):
        with Session(postgres) as db:
            row=cash_ledger.owned(db,user,identity)
            body=CashSplit(version=1,request_key=uuid4(),reason='Подтверждённый разбор',parts=[
                {'amount':'984000','kind':'financing','category_code':'financing','period':'2026-10-01'},
                {'amount':'16000','kind':'financial_expense','category_code':'interest','period':'2026-10-01'}])
            try:cash_splits.save(db,user,row,body);db.commit();return 200
            except HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(attempt,range(2)))==[200,409]
    with Session(postgres) as db:
        totals=cash_ledger.accrual_totals(db,user['tenant_id'],date(2026,10,1),date(2026,10,31))
        assert totals['financial_expense']=='16000.00'
        rows=[{'account':'manual','paid_on':'2026-10-03','direction':'in','amount':'1000000.00','source_key':'b'*64}]
        cash_ledger.match_statement(db,user['tenant_id'],rows);assert rows[0]['existing_id']==identity
