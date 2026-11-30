"""C2–C4: preserve evidence, bank totals, exact allocations and real plan periods."""
import base64
from datetime import date
from decimal import Decimal
from hashlib import sha256
from uuid import uuid4
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from httpx import Response
from pydantic import ValidationError
import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from test_api import client, login
from test_cash_ledger import create, payload
from test_cash_import import row
from apps.api.main import app
from apps.api.models import now
from apps.api.security import actor
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceJob as Job, MarketplaceFact as Fact
from apps.api.opex_models import OpexEntry, CashPayrollGrant
from apps.api.cash_audit_models import CashEntryRevision
from apps.api.cash_split_schemas import CashSplit
from apps.api.services import cash_ledger, cash_splits, money_v2, yandex_market, pnl_sales_import


def split_body(**changes):
    return {'version': 1, 'request_key': str(uuid4()), 'reason': 'Разбор подтверждённого платежа', 'parts': [
        {'amount': '984000.00', 'category_code': 'financing', 'kind': 'financing', 'period': '2026-10-01'},
        {'amount': '16000.00', 'category_code': 'interest', 'kind': 'financial_expense', 'period': '2026-10-01'}], **changes}


def split_operation(client, identity, body, *, preview=False):
    user = client.get('/v3/me').json()
    with Session(client.app.state.engine) as db:
        try:
            row = cash_ledger.owned(db, user, identity)
            values = CashSplit.model_validate(body)
            if preview:
                result = cash_splits.preview(db, user, row, values)
            else:
                result = cash_ledger.present(cash_splits.save(db, user, row, values))
                db.commit()
            return Response(200, json=jsonable_encoder(result))
        except HTTPException as exc:
            return Response(exc.status_code, json={'detail': exc.detail})
        except ValidationError:
            return Response(422)


def test_split_receipt_preserves_bank_amount_import_match_and_adds_only_interest(client):
    from apps.api.domains.cash_ledger import Operation
    login(client); user = client.get('/v3/me').json()
    with Session(app.state.engine) as db:
        bank = cash_ledger.write(db, user, Operation(**payload(amount='1000000.00', paid_on='2026-10-03', period='2026-10-01', kind='financing', category_code='financing', direction='in')),
            source_entry={'source_key':'a'*64,'source':{'document':'synthetic-bank','sheet':'затраты факт'}})
        db.commit(); operation=cash_ledger.present(bank)
    body = split_body(); identity = operation['id']
    preview = split_operation(client, identity, body, preview=True)
    assert preview.status_code == 200, preview.text
    assert preview.json()['valid'] and preview.json()['difference'] == '0.00'
    response = split_operation(client, identity, body); assert response.status_code == 200, response.text
    assert response.json()['amount'] == '1000000.00' and response.json()['direction'] == 'in'
    assert split_operation(client, identity, body).json()['version'] == 2
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry).where(OpexEntry.id == operation['id'])) == 1
        assert cash_ledger.accrual_totals(db, 'demo', date(2026,10,1), date(2026,10,31))['financial_expense'] == '16000.00'
        rows = [{'account':'manual','paid_on':'2026-10-03','direction':'in','amount':'1000000.00','source_key':'b'*64}]
        cash_ledger.match_statement(db, 'demo', rows)
        assert rows[0]['existing_id'] == operation['id']
        revisions = list(db.scalars(select(CashEntryRevision).where(CashEntryRevision.entry_id == operation['id']).order_by(CashEntryRevision.entry_version)))
        assert len(revisions) == 2 and revisions[0].snapshot['amount'] == revisions[1].snapshot['amount']
        assert revisions[-1].snapshot['source']['split']['parts'][1]['amount'] == '16000.00'
    assert client.patch('/v3/expenses/'+operation['id'], json={**operation, 'version':2}).status_code in (409,422)


def test_split_checks_sum_cas_periods_vat_and_does_not_duplicate_bank_cashflow(client):
    login(client); operation = create(client, amount='100.00', paid_on='2026-10-03', period='2026-10-01')
    body = split_body(parts=[{'amount':'60.00','kind':'opex','category_code':'rent','period':'2026-09-01'},
        {'amount':'39.99','kind':'financial_expense','category_code':'interest','period':'2026-10-01'}])
    identity = operation['id']
    assert split_operation(client, identity, body, preview=True).json()['difference'] == '0.01'
    assert split_operation(client, identity, body).status_code == 422
    body['parts'][1]['amount'] = '40.00'
    assert split_operation(client, identity, body).status_code == 200
    assert split_operation(client, identity, {**body,'request_key':str(uuid4())}).status_code == 409
    with Session(app.state.engine) as db:
        assert cash_ledger.accrual_totals(db,'demo',date(2026,9,1),date(2026,9,30))['opex'] == '60.00'
        assert cash_ledger.accrual_totals(db,'demo',date(2026,10,1),date(2026,10,31))['financial_expense'] == '40.00'
        assert db.scalar(select(OpexEntry.amount).where(OpexEntry.id==operation['id'])) == Decimal('100.00')
    assert split_operation(client, identity, {**body,'version':2,'request_key':str(uuid4()),'parts':[body['parts'][0],{**body['parts'][1],'amount':'40.001'}]}).status_code == 422


def test_salary_split_and_its_history_remain_private(client):
    login(client); app.dependency_overrides[actor]=lambda:{'id':'split-owner','tenant_id':'demo','roles':['admin'],'demo':False}
    user=client.get('/v3/me').json()
    with Session(app.state.engine) as db:
        grant=CashPayrollGrant(tenant_id='demo',subject_hash=sha256(user['id'].encode()).hexdigest(),source_ref='synthetic-test');db.add(grant);db.commit()
    operation=create(client, amount='100.00')
    body=split_body(parts=[{'amount':'80','kind':'salary','category_code':'salary','period':'2026-01-01'},
        {'amount':'20','kind':'opex','category_code':'services','period':'2026-01-01'}])
    path='/v3/expenses/'+operation['id']
    assert split_operation(client, operation['id'], body).status_code==200
    app.dependency_overrides[actor]=lambda:{'id':'personal:other','tenant_id':'demo','roles':['head'],'demo':False}
    with Session(app.state.engine) as db, pytest.raises(HTTPException) as missing:
        cash_ledger.owned(db, app.dependency_overrides[actor](), operation['id'])
    assert missing.value.status_code==404
    assert client.get(path+'/history').status_code==404


@pytest.mark.parametrize('sheet,expected',[('personal_manager','services'),('new_unexplained_service','other')])
def test_existing_yandex_service_rows_are_classified_without_rewriting_evidence(client,sheet,expected):
    login(client)
    with Session(app.state.engine) as db:
        account=Account(tenant_id='demo',provider='ym',account_key='synthetic-services',label='Учебный ЯМ',secret_ref='synthetic');db.add(account);db.flush()
        job=Job(tenant_id='demo',account_id=account.id,stream_id='synthetic',kind='finance',since=date(2026,10,1),until=date(2026,10,31),status='done',next_attempt_at=now());db.add(job);db.flush()
        fact=Fact(tenant_id='demo',account_id=account.id,job_id=job.id,kind='finance',day=date(2026,10,15),external_sku='',source_id='service',category='unclassified',amount=Decimal('-10000'),raw={'_sheet':sheet},payload_hash='0'*64);db.add(fact);db.commit()
        result=money_v2.finance(db,{'tenant_id':'demo','id':'test','roles':['head']},date(2026,10,1),date(2026,10,31))
        provider=next(p for p in result['providers'] if p['account_id']==account.id)
        assert provider['lines']==[{'key':expected,'label':money_v2.GROUPS[expected],'amount':'-10000.00'}]
        assert provider['fees']=='-10000.00'
        assert bool(provider['unknown']) == (expected=='other')
        db.refresh(fact);assert fact.category=='unclassified' and fact.amount==Decimal('-10000')
        assert yandex_market.SERVICE_GROUPS['personal_manager']=='services'


def sales_book():
    return {'sheets':[{'name':'план затрат','rows':[
        row(1,M='ФАКТ',T='ПРОГНОЗ',U='ПРОГНОЗ',V='ПРОГНОЗ',AA='ПРОГНОЗ',AB='ПРОГНОЗ',AC='ПРОГНОЗ'),
        row(2,M='январь 2026',T='август 2026',U='август 2028',V='август 2033',AA='сентябрь 2026',AB='октябрь 2026',AC='ноябрь 2027'),
        row(64,A='ОБЩИЕ ПРОДАЖИ факт/прогноз',M='10213593',T='14925233',U='20407796',V='20407796',AA='12541390',AB='1.22E7',AC='1.54E7')]}]}


@pytest.mark.parametrize('month,amount',[('2026-08','14925233.00'),('2026-10','12200000.00')])
def test_sales_budget_uses_forecast_columns_and_corrected_month_order(client,month,amount,monkeypatch):
    login(client);book=sales_book();result=pnl_sales_import.preview(book,month,'synthetic.xlsx')
    assert result['rows'][0]['amount']==amount
    assert all(int(r['month'][:4])<2028 for r in result['months'])
    assert result['months'][-1]['month']=='2026-11' and result['months'][-1]['period_issue']=='year_corrected'
    from apps.api.services import pnl_management
    monkeypatch.setattr(pnl_management.calculation_import,'read_file',lambda content,name:book)
    preview=client.post(f'/v3/finance/advanced/budget/{month}/import-preview',json={'target':'budget','file_name':'synthetic.xlsx','content_base64':base64.b64encode(b"synthetic plan").decode()})
    assert preview.status_code==200,preview.text
    assert preview.json()['rows'][0]['amount']==amount
    saved=client.put(f'/v3/finance/advanced/budget/{month}/plan',json={'budget_version':0,'lines':[{'code':'sales','amount':amount}]})
    assert saved.status_code==200,saved.text
    assert saved.json()['budget']['lines']['sales']==amount
