"""Management controls: protected manual facts, planning and single expense recognition."""
import base64
import hashlib
import json
from io import BytesIO
from zipfile import ZipFile
from datetime import date
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
import pytest
from sqlalchemy import select,text
from sqlalchemy.orm import Session
from apps.api.main import app
from apps.api.models import now
from apps.api.opex_models import OpexEntry,CashAccount,CashPayrollGrant
from apps.api.security import actor
from apps.api.pnl_models import PnlMonth
from apps.api.pnl_schemas import PnlForecastSave
from apps.api.services import pnl, pnl_management
from test_api import client,login
from test_pnl import get,values,saved,MONTH,PATH,transition


def test_new_sources_preserve_manual_values_until_explicit_review(client):
    report=saved(client,values(get(client)))
    with Session(app.state.engine) as db:
        db.add(OpexEntry(tenant_id='demo',day=date(2026,9,5),period=date(2026,9,1),amount=Decimal('20'),
            category='Услуги',category_code='services',kind='opex',created_by='fixture'));db.commit()
    current=client.get(PATH).json();line=next(r for r in current['rows'] if r['code']=='company_opex')
    assert line['amount']=='100.00' and line['manual_stale'] and not current['can_close']
    body={'version':current['version'],'source_hash':current['source_hash'],'settings':current['settings'],
          'lines':[{'code':'company_opex','mode':'replace','amount':'100.00','source_note':'Включает все расходы по сверке',
                    'verified':True,'source_proof':line['auto']['basis_hash']}]}
    checked=saved(client,body)
    assert not next(r for r in checked['rows'] if r['code']=='company_opex')['manual_stale']
    history=client.get(PATH+'/history').json()['items']
    assert history[0]['changes'][0]['before'] and history[0]['changes'][0]['after']


def test_approved_plan_is_separate_from_working_plan_and_forecast(client):
    get(client)
    plan=client.put(PATH+'/plan',json={'budget_version':0,'lines':[{'code':'sales','amount':'1000.00'}]})
    assert plan.status_code==200,plan.text
    approved=client.post(PATH+'/approve',json={'budget_version':1,'reason':'Базовый план месяца'});assert approved.status_code==200,approved.text
    current=client.put(PATH+'/plan',json={'budget_version':1,'lines':[{'code':'sales','amount':'2000.00'}]}).json()
    assert current['budget']['approved']['lines']['sales']=='1000.00' and current['budget']['lines']['sales']=='2000.00'
    assert next(r for r in current['rows'] if r['code']=='sales')['plan']=='1000.00'
    proof=current['forecast']['current_source_proof']
    user={'id':'fixture','tenant_id':'demo','roles':['head']}
    body=PnlForecastSave(version=0,source_proof=proof,lines=[{'code':'sales','amount':'1500.00'}],reason='Ожидание с учётом заявок')
    with Session(app.state.engine) as db:
        forecast=pnl_management.save_forecast(db,user,MONTH,body)
        db.commit()
        assert forecast['forecast']['lines']['sales']=='1500.00'
        with pytest.raises(HTTPException) as conflict:
            pnl_management.save_forecast(db,user,MONTH,body)
        assert conflict.value.status_code==409
    login(client,'finance')
    assert client.post(PATH+'/approve',json={'budget_version':2,'reason':'Недостаточно прав'}).status_code==403


def test_spreadsheet_preview_is_read_only_and_reports_ambiguous_rows(client):
    get(client)
    contents='Статья;Сумма;Основание\nВыручка от продаж;1234,56;Реестр продаж\nНеизвестная статья;10;Документ\n'
    response=client.post(PATH+'/import-preview',json={'file_name':'october.csv','content_base64':base64.b64encode(contents.encode()).decode()})
    assert response.status_code==200,response.text
    rows=response.json()['rows'];assert rows[0]['code']=='sales' and rows[0]['amount']=='1234.56' and not rows[0]['error']
    assert rows[1]['error']
    with Session(app.state.engine) as db:assert db.scalar(select(PnlMonth)) is None


def test_xlsx_cached_formula_is_not_accepted_as_a_confirmed_amount(client):
    get(client);buffer=BytesIO();ns='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
    with ZipFile(buffer,'w') as book:
        book.writestr('xl/workbook.xml','<workbook xmlns="'+ns+'" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Октябрь" sheetId="1" r:id="rId1"/></sheets></workbook>')
        book.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        book.writestr('xl/worksheets/sheet1.xml','<worksheet xmlns="'+ns+'"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>sales</t></is></c><c r="B1"><f>1000+1</f><v>1001</v></c></row></sheetData></worksheet>')
    response=client.post(PATH+'/import-preview',json={'file_name':'formula.xlsx','content_base64':base64.b64encode(buffer.getvalue()).decode()})
    assert response.status_code==200,response.text
    assert 'Формулы' in response.json()['rows'][0]['error']


def test_closed_report_is_repeatably_readable_in_one_session(client):
    report=saved(client,values(get(client)));closed=transition(client,'close',report);assert closed.status_code==200,closed.text
    with Session(app.state.engine) as db:
        user={'id':'fixture','tenant_id':'demo','roles':['head']}
        first=pnl.report(db,user,'2026-09');second=pnl.report(db,user,'2026-09')
        assert first['totals']==second['totals']


def request_body():
    return {'request_key':str(uuid4()),'title':'Услуга за октябрь','counterparty':'Сервисная компания',
        'amount':'12000.00','currency':'RUB','pnl_code':'company_opex','allocations':[{'month':'2026-10','amount':'12000.00'}],
        'payment_schedule':[{'id':'advance','label':'Аванс','due_on':'2026-09-15','amount':'5000.00'},
                            {'id':'final','label':'Остаток','due_on':'2026-11-02','amount':'7000.00'}],
        'source_note':'Акт услуги за октябрь','documents':['Акт № 1'], 'is_payroll':False}


def pay(client,row,amount,paid_on,period,stage):
    operation=client.post('/v3/quick-create/expense',json={'paid_on':paid_on,'period':period,'amount':amount,'account':'manual',
        'kind':'opex','direction':'out','category_code':'services','counterparty':'Сервисная компания','note':'Оплата услуги'})
    assert operation.status_code==201,operation.text
    cash=operation.json()
    response=client.post(f'/v3/finance/advanced/requests/{row['id']}/payments',json={'version':row['version'],
        'request_key':str(uuid4()),'cash_entry_id':cash['id'],'cash_version':cash['version'],'amount':amount,'stage_id':stage,'reason':'Оплата по графику'})
    assert response.status_code==200,response.text
    return response.json()


def auto_opex(client,month):
    response=client.get(f'/v3/finance/advanced/budget/{month}');assert response.status_code==200,response.text
    return next(r['auto']['amount'] for r in response.json()['rows'] if r['code']=='company_opex')
