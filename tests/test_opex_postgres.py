"""Native PostgreSQL: full numeric(18,2) precision and concurrent CAS."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.domains.opex import Create, Patch, create, delete, edit, journal
from apps.api.opex_models import OpexEntry
from apps.api.models import Audit
USER={'tenant_id':'opex-test','id':'finance-test','roles':['finance']}


def test_native_numeric_maximum_cents_and_period_totals(postgres):
    with Session(postgres) as db:
        first=create(Create(day=date(2026,1,1),amount='1234567890123456.78',category='Аренда'),USER,db)
        second=create(Create(day=date(2026,1,31),amount='0.01',category='Сервисы'),USER,db)
        assert first['amount']=='1234567890123456.78'
        report=journal(date(2026,1,1),date(2026,1,31),0,USER,db)
        assert report['total']=='1234567890123456.79' and report['monthly_average']==report['total']
        assert db.get(OpexEntry,first['id']).amount==Decimal('1234567890123456.78')
        delete(first['id'],1,USER,db)
        report=journal(date(2026,1,1),date(2026,1,31),0,USER,db)
        assert report['count']==1 and report['total']=='0.01' and report['items'][0]['id']==second['id']


def test_two_concurrent_editors_have_one_winner_and_one_conflict(postgres):
    with Session(postgres) as db:
        row=create(Create(day=date(2026,1,1),amount='1.00',category='Аренда'),USER,db)
    def attempt(value):
        with Session(postgres) as db:
            try:return edit(row['id'],Patch(version=1,amount=value),USER,db)['version']
            except HTTPException as error:return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(attempt,['2.01','3.02']))
    assert sorted(results)==[2,409]
    with Session(postgres) as db:
        assert db.get(OpexEntry,row['id']).version==2
        assert len(list(db.scalars(select(Audit).where(Audit.tenant_id==USER['tenant_id'],Audit.action=='opex.updated'))))==1
