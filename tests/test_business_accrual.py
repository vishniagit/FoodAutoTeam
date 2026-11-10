"""Approved service, cash advance and signed correction share one recognition."""
from datetime import date
from decimal import Decimal
from sqlalchemy.orm import Session
from test_expense_requests import client,expenses,create,approve,action,cash,pay
from apps.api.services.business_accrual import projection
from apps.api.services import expense_structure,pnl_sources
from apps.api.pnl_schemas import PnlSettings
from apps.api.opex_models import OpexEntry,CashPolicy
from uuid import uuid4


def amount(engine,month):
    with Session(engine) as db:
        return projection(db,'demo',date(2026,month,1),date(2026,month,28))


def test_unpaid_service_advance_and_final_payment_match_pnl_and_structure_once(expenses):
    api,user,engine=expenses;row,_=create(api);row=approve(api,user,row)
    advance=cash(api,'5000.00','2026-09-15')
    response,_=pay(api,row,advance,'5000.00',stage_id='advance');assert response.status_code==200,response.text
    row=response.json()
    assert amount(engine,9)['summary']['opex']=='0.00'
    response,_=action(api,row,'confirm');assert response.status_code==200,response.text
    row=response.json()
    final=cash(api,'7000.00','2026-11-03')
    response,_=pay(api,row,final,'7000.00',stage_id='final');assert response.status_code==200,response.text
    assert amount(engine,11)['summary']['opex']=='0.00'
    assert amount(engine,10)['summary']['opex']=='12000.00'
    with Session(engine) as db:
        since,until=date(2026,10,1),date(2026,10,31)
        pnl=pnl_sources.automatic(db,user,since,until,PnlSettings(business_expenses_confirmed=True))
        structure=expense_structure.snapshot(db,user,since,until)
        business=sum((Decimal(item['amount']) for item in structure['rows'] if item['group'] not in {'goods','marketplace','unclassified'} and item.get('included',True) and item['amount'] is not None),Decimal(0))
        assert pnl['rows']['company_opex']['amount']=='12000.00'
        assert business==Decimal('12000.00')
        assert projection(db,'demo',date(2026,10,5),date(2026,10,20))['summary']['compatible_window'] is False


def test_signed_correction_reduces_the_shared_accrual_without_inventing_cash(expenses):
    api,user,engine=expenses;row,_=create(api);row=approve(api,user,row)
    response,_=action(api,row,'confirm');assert response.status_code==200,response.text
    row=response.json()
    correction,_=create(api,correction_of=row['id'],amount='-2000.00',allocations=[{'month':'2026-10','amount':'-2000.00'}],payment_schedule=[])
    correction=approve(api,user,correction)
    response,_=action(api,correction,'confirm');assert response.status_code==200,response.text
    result=amount(engine,10)
    assert result['summary']['opex']=='10000.00' and result['summary']['financial_expense']=='0.00'
    assert len(result['ledger'])==0 and len(result['recognized'])==2


def test_custom_advertising_destination_uses_selected_source_not_office_fallback(expenses):
    api,user,engine=expenses
    response=api.post('/v2/finance/cash-ledger/dictionary/categories',json={'code':'custom_ads','name':'Согласованная реклама',
        'kind':'opex','direction':'out','pnl_code':'advertising'})
    assert response.status_code==201,response.text
    cash(api,'300.00','2026-10-10',category_code='custom_ads')
    with Session(engine) as db:
        result=projection(db,'demo',date(2026,10,1),date(2026,10,31))
        assert result['ledger_by_pnl']['advertising']==300 and result['summary']['opex']=='0.00'
        db.add(CashPolicy(tenant_id='demo',ads_source='bank'));db.commit()
    with Session(engine) as db:
        result=projection(db,'demo',date(2026,10,1),date(2026,10,31))
        assert result['categories']['ads']=='300.00' and result['summary']['opex']=='300.00'
        pnl=pnl_sources.automatic(db,user,date(2026,10,1),date(2026,10,31),PnlSettings(business_expenses_confirmed=True))
        assert pnl['rows']['advertising']['amount']=='300.00' and pnl['rows']['company_opex']['amount']=='0.00'


def test_closed_structure_keeps_pnl_snapshot_when_live_ledger_changes(client,monkeypatch):
    from test_pnl import get,values,saved,transition
    from apps.api.main import app
    from apps.api.services import pnl
    monkeypatch.setattr(pnl,'today',lambda:date(2026,10,24))
    report=saved(client,values(get(client)))
    response=transition(client,'close',report);assert response.status_code==200,response.text
    path='/v2/finance/structure?since=2026-09-01&until=2026-09-30'
    first=client.get(path);assert first.status_code==200,first.text
    data=first.json();assert data['frozen'] and data['total']['units'] is None
    assert data['pnl_bridge']['status']=='closed' and data['total']['profit_net']=='300.00'
    combined_path='/v2/finance/structure?since=2026-08-01&until=2026-09-30'
    combined=client.get(combined_path).json()
    assert combined['closed_months']==['2026-09']
    with Session(app.state.engine) as db:
        db.add(OpexEntry(id=str(uuid4()),tenant_id='demo',day=date(2026,9,15),period=date(2026,9,1),amount=Decimal('9999.00'),
            kind='opex',category_code='rent',category='Synthetic new live cost',created_by='synthetic'))
        db.commit()
    after=client.get(path).json()
    assert after['total']==data['total'] and after['rows']==data['rows'] and after['pnl_bridge']==data['pnl_bridge']
    assert client.get(combined_path).json()['rows']==combined['rows']
