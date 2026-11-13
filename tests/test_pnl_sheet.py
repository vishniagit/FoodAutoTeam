"""Real multi-month decisions: atomicity, durable retries, audit and closed slices."""
from uuid import uuid4
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from test_api import client,login
from test_pnl import values
from apps.api.main import app
from apps.api.pnl_models import PnlMonth,PnlChange,PnlPlanRevision
from apps.api.calculation_models import CalculationRecord
from apps.api.security import actor

ROOT='/pnl-sheet'


def reports(client):
    login(client)
    response=client.get(ROOT+'?since=2026-08&until=2026-09')
    assert response.status_code==200,response.text
    return response.json()['months']


def actual(data,**changes):
    return {'month':data['month'],**values(data,**changes)}


def request(mode,months):
    return {'request_key':str(uuid4()),'mode':mode,'reason':'Сверка руководителя по документам','months':months}


def test_range_is_full_editable_reports_but_read_never_creates_months(client):
    data=reports(client)
    assert [m['month'] for m in data]==['2026-08','2026-09']
    assert all(m['version']==0 and len(m['source_hash'])==64 and m['can_write'] for m in data)
    assert all(m['rows'][0]['amount'] is None for m in data)
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PnlMonth))==0
    assert client.get(ROOT+'?since=2025-01&until=2026-09').status_code==422
    assert client.get(ROOT+'?since=2026-10&until=2026-09').status_code==422
    login(client,'analyst')
    assert client.get(ROOT+'?since=2026-08&until=2026-09').json()['months'][0]['can_write'] is False


def test_two_month_save_is_atomic_durable_idempotent_and_attributed(client):
    data=reports(client);body=request('actual',[actual(data[1],company_opex='200.01'),actual(data[0],company_opex='100.02')])
    response=client.post(ROOT+'/save',json=body);assert response.status_code==200,response.text
    result=response.json()
    assert [m['month'] for m in result['months']]==['2026-08','2026-09']
    assert result['changed_cells']>0 and result['actor'] and result['created_at']
    assert all(m['version']==1 for m in result['months'])
    assert all('details'not in r['auto'] for m in result['months'] for r in m['rows'])
    repeated=client.post(ROOT+'/save',json=body).json()
    assert repeated['request_key']==result['request_key'] and repeated['created_at']==result['created_at']
    assert repeated['replayed'] is True and all(m['version']==1 for m in repeated['months'])
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PnlChange))==2
        assert db.scalar(select(func.count()).select_from(CalculationRecord).where(CalculationRecord.kind=='pnl_sheet_save'))==1
    history=client.get(ROOT+'/history?since=2026-08&until=2026-09').json()['items']
    assert len(history)==1 and history[0]['reason']==body['reason']
    assert history[0]['actor']==result['actor'] and len(history[0]['months'])==2
    assert history[0]['changes'] and any(c['code']=='company_opex' for c in history[0]['changes'])
    changed={**body,'reason':'Другое основание'}
    assert client.post(ROOT+'/save',json=changed).status_code==409
    app.dependency_overrides[actor]=lambda:{'id':'different-writer','tenant_id':'demo','roles':['head'],'demo':False}
    assert client.post(ROOT+'/save',json=body).status_code==409


def test_later_source_conflict_rolls_back_earlier_month_and_journal(client):
    data=reports(client);second=actual(data[1]);second['source_hash']='0'*64
    response=client.post(ROOT+'/save',json=request('actual',[actual(data[0]),second]))
    assert response.status_code==409,response.text
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PnlMonth))==0
        assert db.scalar(select(func.count()).select_from(PnlChange))==0
        assert db.scalar(select(func.count()).select_from(CalculationRecord).where(CalculationRecord.kind=='pnl_sheet_save'))==0


def test_validation_and_duplicate_months_do_not_partially_write(client):
    data=reports(client)
    duplicate=request('actual',[actual(data[0]),actual(data[0])])
    assert client.post(ROOT+'/save',json=duplicate).status_code==422
    invalid=actual(data[1]);invalid['lines'][0]['amount']=12.34
    assert client.post(ROOT+'/save',json=request('actual',[actual(data[0]),invalid])).status_code==422
    for invalid_lines in (None,123,{'code':'sales'}):
        malformed={**actual(data[0]),'lines':invalid_lines}
        assert client.post(ROOT+'/save',json=request('actual',[malformed])).status_code==422
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PnlMonth))==0


def test_budget_and_forecast_are_independent_and_keep_approved_plan(client):
    data=reports(client)
    budget=request('budget',[{'month':m['month'],'budget_version':0,'lines':[{'code':'sales','amount':'2000.12'}]} for m in data])
    saved=client.post(ROOT+'/save',json=budget);assert saved.status_code==200,saved.text
    for m in saved.json()['months']:
        assert m['version']==1 and m['budget']['version']==1
        assert next(r for r in m['rows'] if r['code']=='sales')['amount'] is None
    approved=client.post('/pnl/2026-08/budget/approve',json={'budget_version':1,'reason':'Утверждённый план'})
    assert approved.status_code==200,approved.text
    changed=client.post(ROOT+'/save',json=request('budget',[{'month':'2026-08','budget_version':1,'lines':[{'code':'sales','amount':'3000.01'}]}]))
    assert changed.status_code==200,changed.text
    assert changed.json()['months'][0]['budget']['approved']['lines']['sales']=='2000.12'
    current=client.get(ROOT+'?since=2026-08&until=2026-09').json()['months']
    forecasts=[{'month':m['month'],'version':m['forecast']['version'],'source_proof':m['forecast']['current_source_proof'],
                'lines':[{'code':'sales','amount':'4000.34'}]} for m in current]
    forecasts[1]['source_proof']='0'*64
    assert client.post(ROOT+'/save',json=request('forecast',forecasts)).status_code==409
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PnlPlanRevision).where(PnlPlanRevision.kind=='forecast'))==0
    forecasts[1]['source_proof']=current[1]['forecast']['current_source_proof']
    response=client.post(ROOT+'/save',json=request('forecast',forecasts));assert response.status_code==200,response.text
    assert all(m['forecast']['lines']['sales']=='4000.34' for m in response.json()['months'])


def test_closed_month_blocks_entire_batch_in_all_modes(client):
    data=reports(client)
    response=client.post(ROOT+'/save',json=request('actual',[actual(data[1])]))
    assert response.status_code==200,response.text
    closed=response.json()['months'][0]
    result=client.post('/pnl/2026-09/close',json={'version':closed['version'],'source_hash':closed['source_hash'],'reason':'Закрыт руководителем'})
    assert result.status_code==200,result.text
    for mode in ('actual','budget','forecast'):
        current=client.get(ROOT+'?since=2026-08&until=2026-09').json()['months']
        payload=[actual(m) for m in current] if mode=='actual' else [
            {'month':m['month'],'budget_version':m['budget']['version'],'lines':[{'code':'sales','amount':'1.00'}]} if mode=='budget' else
            {'month':m['month'],'version':m['forecast']['version'],'source_proof':m['forecast']['current_source_proof'],'lines':[{'code':'sales','amount':'1.00'}]} for m in current]
        assert client.post(ROOT+'/save',json=request(mode,payload)).status_code==409
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(PnlMonth))==1
        assert db.scalar(select(PnlMonth.status))=='closed'


def test_readonly_role_cannot_write_and_tenant_histories_are_isolated(client):
    data=reports(client);body=request('actual',[actual(data[0])])
    saved=client.post(ROOT+'/save',json=body);assert saved.status_code==200,saved.text
    own=saved.json()['months'][0]['id'];login(client,'analyst')
    assert client.post(ROOT+'/save',json=body).status_code==403
    app.dependency_overrides[actor]=lambda:{'id':'foreign','tenant_id':'foreign','roles':['head'],'demo':False}
    assert client.get(ROOT+'/history?since=2026-08&until=2026-09').json()['items']==[]
    response=client.post(ROOT+'/save',json=body)
    assert response.status_code==200,response.text
    assert response.json()['months'][0]['id']!=own
    history=client.get(ROOT+'/history?since=2026-08&until=2026-09').json()['items']
    assert len(history)==1 and history[0]['actor']=='foreign'


def test_history_filters_months_before_limiting_and_retains_cell_values(client):
    data=reports(client);response=client.post(ROOT+'/save',json=request('actual',[actual(data[0])]))
    assert response.status_code==200,response.text
    with Session(app.state.engine) as db:
        for _ in range(105):
            db.add(CalculationRecord(tenant_id='demo',kind='pnl_sheet_save',request_key='unrelated:'+str(uuid4()),
                request_hash='a'*64,fingerprint='a'*64,created_by='fixture',snapshot={'actor':'fixture','reason':'Другой месяц',
                    'mode':'actual','months':[{'month':'2020-01','version':1,'changed_cells':1}],'changes':[]}))
        db.commit()
    history=client.get(ROOT+'/history?since=2026-08&until=2026-08').json()
    assert history['count']==1 and len(history['items'])==1 and history['has_more'] is False
    sales=next(c for c in history['items'][0]['changes'] if c['code']=='sales')
    assert sales['before_amount'] is None and sales['after_amount']=='1000.12'


def test_retry_returns_current_closed_report_without_repeating_the_write(client):
    data=reports(client);body=request('actual',[actual(data[0])])
    first=client.post(ROOT+'/save',json=body);assert first.status_code==200,first.text
    month=first.json()['months'][0]
    closed=client.post('/pnl/2026-08/close',json={'version':month['version'],'source_hash':month['source_hash'],'reason':'Закрыто после сохранения'})
    assert closed.status_code==200,closed.text
    retried=client.post(ROOT+'/save',json=body)
    assert retried.status_code==200,retried.text
    assert retried.json()['replayed'] is True and retried.json()['months'][0]['status']=='closed'
    with Session(app.state.engine) as db:assert db.scalar(select(func.count()).select_from(PnlChange))==1
