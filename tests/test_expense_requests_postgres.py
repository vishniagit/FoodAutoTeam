"""Native expense confirmation and competing partial cash attribution."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
import pytest
from sqlalchemy import func,select,text
from sqlalchemy.orm import Session
from test_postgres import postgres as postgres

from apps.api.expense_schemas import Create,Action,ReasonAction,Payment
from apps.api.expense_models import ExpenseAccrual,ExpenseRequest,ExpensePaymentAllocation
from apps.api.approval_policy_models import ApprovalExecution
from apps.api.opex_models import OpexEntry
from apps.api.domains.approvals import decide,DecisionInput
from apps.api.services import expense_requests as service

USER={'id':'native-finance','tenant_id':'native-expense','roles':['finance'],'demo':False}
HEAD={**USER,'id':'native-head','roles':['head']}


def approved(engine,amount='12000.00'):
    with Session(engine) as db:
        body=Create(request_key=uuid4(),title='Native service',counterparty='Synthetic LLC',amount=amount,pnl_code='company_opex',
            allocations=[{'month':'2026-10','amount':amount}],source_note='Native explicit service evidence')
        row=service.create(db,USER,body)
        row=service.action(db,USER,row['id'],Action(version=row['version'],request_key=uuid4()),'submitted');db.commit()
    with Session(engine) as db:decide(row['approval_id'],DecisionInput(version=row['approval_version'],decision='approve'),HEAD,db)
    with Session(engine) as db:return service.present(db,USER,service.owned(db,USER,row['id']))


def test_native_confirmation_is_one_atomic_accrual_and_execution(postgres):
    row=approved(postgres)
    def confirm(index):
        with Session(postgres) as db:
            try:
                result=service.action(db,USER,row['id'],ReasonAction(version=row['version'],request_key=uuid4(),reason='Native fact checked'),'confirmed')
                db.commit();return result['status']
            except HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(confirm,range(2)))
    assert sorted(map(str,results))==['409','confirmed']
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(ExpenseAccrual))==1
        assert db.scalar(select(func.count()).select_from(ApprovalExecution).where(ApprovalExecution.object_type=='expense_request'))==1
    with pytest.raises(Exception,match='append-only'):
        with postgres.begin() as db:db.execute(text('UPDATE expense_accruals SET amount=1'))


def test_native_one_bank_payment_cannot_be_overallocated_to_two_expenses(postgres):
    rows=[approved(postgres) for _ in range(2)]
    with Session(postgres) as db:
        cash=OpexEntry(tenant_id=USER['tenant_id'],day=date(2026,9,15),period=date(2026,9,1),amount=Decimal(10000),category='Synthetic rent',
            category_code='rent',kind='opex',direction='out',counterparty='Synthetic LLC',account='manual',planned=False,review=False,created_by=USER['id'])
        db.add(cash);db.commit();identity=cash.id;version=cash.version
    def allocate(row):
        with Session(postgres) as db:
            try:
                body=Payment(version=row['version'],request_key=uuid4(),cash_entry_id=identity,cash_version=version,amount='7000.00',reason='Native checked allocation')
                service.allocate(db,USER,row['id'],body);db.commit();return 200
            except HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(allocate,rows))
    assert sorted(results)==[200,422]
    with Session(postgres) as db:
        assert service.allocated_payment_amounts(db,USER['tenant_id'],[identity])=={identity:Decimal(7000)}
        assert db.scalar(select(func.count()).select_from(ExpensePaymentAllocation))==1
        assert all(db.get(ExpenseRequest,row['id']).status=='submitted' for row in rows)
