"""Configurable report preview, current authority and at-most-once delivery.

All Telegram calls are fakes. These tests use their own minimal SQLite file.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import io
import json
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from apps.api import security
from apps.api.models import Audit, SKU
from apps.api.calculation_models import CalculationRecord as Record
from apps.api.workspace_models import Employee
from apps.api.role_policy_models import RolePolicy
from apps.api.access_policy_models import AccessPolicy, AccessPolicyEvidence
from apps.api.domains.telegram_reports import router
from apps.api.services import telegram_report as tg, telegram_report_settings as config, telegram_report_delivery as delivery
from apps.worker import telegram_report as cli

ROOT='/v2/settings/telegram-report'
AT=datetime(2026,11,2,3,30,tzinfo=timezone.utc)
DUE=AT+timedelta(hours=1)
TOKEN='123456:'+('s'*35)


def sales(_db,user,since,until):
    assert user['tenant_id'] in {'one','other'}
    return {'since':str(since),'until':str(until),'providers':[{'provider':provider,'complete':True,'current':{'net':str(amount)}} for provider,amount in [('wb',1000),('ozon',500)]],
        'products':[{'id':'sku-1','code':'SOURCE-1','name':'Товар <ваниль>','channels':{'wb':{'revenue':'1000'},'ozon':{'revenue':'500'}}}]}


@pytest.fixture
def configured_app(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'telegram.db'),connect_args={'check_same_thread':False})
    for model in (SKU,Record,Audit,Employee,AccessPolicy,AccessPolicyEvidence,RolePolicy):model.__table__.create(engine)
    with Session(engine) as db:
        db.add(Employee(tenant_id='one',subject='owner',name='Synthetic owner',roles=['head'],active=True));db.commit()
    actor={'id':'owner','tenant_id':'one','roles':['head'],'demo':False}
    app=FastAPI();app.state.engine=engine;app.include_router(router);app.dependency_overrides[security.actor]=lambda:actor
    monkeypatch.setattr(config,'now',lambda:AT)
    monkeypatch.setattr(delivery,'now',lambda:DUE)
    monkeypatch.setattr(config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':TOKEN,'TELEGRAM_REPORT_CHAT_IDS':'42,-1001:7'})
    monkeypatch.setenv('MARKETPLACE_TENANT_ID','one')
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(tmp_path/'telegram.db'))
    monkeypatch.setattr(tg.money_v2,'sales',sales)
    monkeypatch.setattr(tg,'call',lambda *_args,**_kwargs:pytest.fail('No test may use Telegram network transport'))
    calls=[]
    monkeypatch.setattr(tg,'send',lambda token,target,report,**kwargs:calls.append((token,target,tg.plain_html(report))) or 'sendMessage')
    with TestClient(app) as client:yield client,engine,actor,calls
    engine.dispose()


def get(client):
    response=client.get(ROOT);assert response.status_code==200,response.text
    return response.json()


def save(client,version=0,**changes):
    current=get(client)
    values={**current['settings'],'providers':['wb','ozon'],'targets':[row['key'] for row in current['connection']['destinations']],**changes}
    body={**values,'version':version,'request_key':str(uuid4())}
    response=client.put(ROOT,json=body)
    assert response.status_code==200,response.text
    return response.json(),body


def test_unconfigured_worker_does_not_adopt_legacy_environment_or_send(configured_app):
    client,engine,_,calls=configured_app
    assert not get(client)['settings']['enabled'] and get(client)['legacy_active']
    result=delivery.tick(engine)
    assert not result['configured'] and not calls


def test_settings_revisions_are_exact_and_never_expose_token_or_chat_id(configured_app):
    client,engine,_,calls=configured_app
    value,body=save(client,title='Сводка команды',top_count=3)
    assert value['version']==1 and value['settings']['top_count']==3 and not value['settings']['enabled']
    assert client.put(ROOT,json=body).json()['unchanged']
    assert client.put(ROOT,json={**body,'title':'Другое содержание'}).status_code==409
    assert client.put(ROOT,json={**body,'request_key':str(uuid4())}).status_code==409
    assert TOKEN not in json.dumps(value) and '-1001:7' not in json.dumps(value)
    with Session(engine) as db:
        row=db.scalar(select(Record).where(Record.kind==config.KIND))
        assert TOKEN not in str(row.snapshot) and '-1001:7' not in str(row.snapshot)
        assert db.scalar(select(func.count()).select_from(Record))==1
    assert not calls


@pytest.mark.parametrize('role',['viewer','buyer','logistician','finance','marketplace_manager','designer','product_manager','analyst'])
def test_configuration_requires_manager_authority(configured_app,role):
    client,_,actor,calls=configured_app;actor['roles']=[role]
    assert client.get(ROOT).status_code==403
    assert client.post(ROOT+'/preview',json={'settings':config.ReportOptions().model_dump(),'version':0}).status_code==403
    assert not calls


def test_enabling_requires_current_active_employee_and_connected_targets(configured_app):
    client,engine,_,_=configured_app
    body={**get(client)['settings'],'version':0,'request_key':str(uuid4()),'enabled':True,'targets':[get(client)['connection']['destinations'][0]['key']]}
    with Session(engine) as db:db.scalar(select(Employee)).active=False;db.commit()
    assert client.put(ROOT,json=body).status_code==403
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Record))==0
    body['enabled']=False
    assert client.put(ROOT,json=body).status_code==200  # preparation remains available


def test_preview_uses_selected_sources_sections_and_period_without_sending(configured_app):
    client,_,_,calls=configured_app
    settings={**get(client)['settings'],'providers':['wb'],'sections':['total'],'comparison':False,'title':'Отчёт <команды>','period':'last_7_days'}
    response=client.post(ROOT+'/preview',json={'settings':settings,'version':0,'until':'2026-11-01'})
    assert response.status_code==200,response.text
    preview=response.json()
    assert preview['since']=='2026-10-26' and preview['until']=='2026-11-01'
    assert 'WB —' in preview['text'] and 'Ozon' not in preview['text'] and 'Топ SKU' not in preview['text']
    assert 'Сравнение' not in preview['text'] and '↑' not in preview['text'] and '&lt;команды&gt;' in preview['html']
    assert preview['external_messages_sent']==0 and not calls


def test_preview_of_saved_configuration_rechecks_employee_deactivation(configured_app):
    client,engine,_,_=configured_app
    value,_=save(client,enabled=True)
    with Session(engine) as db:db.scalar(select(Employee)).active=False;db.commit()
    response=client.post(ROOT+'/preview',json={'settings':value['settings'],'version':1,'until':'2026-11-01'})
    assert response.status_code==403
    assert delivery.tick(engine)['status']=='current_authority_blocked'


def test_current_permission_denial_blocks_scheduled_report(configured_app,monkeypatch):
    from apps.api.services.access_policy import calculate
    client,engine,_,calls=configured_app;save(client,enabled=True)
    monkeypatch.setattr(config,'resolve',lambda db,actor:calculate(actor,{'brands':{'mode':'all'},'categories':{'mode':'all'},'denies':['marketplace_reports.read']},1))
    assert delivery.tick(engine)['status']=='current_authority_blocked' and not calls


def test_worker_and_existing_cron_share_claims_without_duplicate_messages(configured_app,monkeypatch,capsys):
    client,engine,_,calls=configured_app;save(client,enabled=True)
    first=delivery.tick(engine)
    assert first['sent']==2 and [target for _,target,_ in calls]==['42','-1001:7']
    assert delivery.tick(engine)['skipped']==2 and len(calls)==2
    monkeypatch.setattr(cli,'require_current_schema',lambda engine:None)
    monkeypatch.setattr('sys.argv',['telegram_report','send','--final'])
    assert cli.main()==0 and len(calls)==2
    assert 'skipped' in capsys.readouterr().out
    history=client.get(ROOT+'/history').json()['items']
    assert len(history)==2 and all(row['status']=='sent' for row in history)
    assert '-1001:7' not in json.dumps(history)


def test_changed_schedule_and_recipients_wait_for_next_slot_and_cannot_reopen_window(configured_app,monkeypatch):
    client,engine,_,calls=configured_app
    keys=[row['key'] for row in get(client)['connection']['destinations']]
    save(client,enabled=True,targets=keys[:1])
    assert delivery.tick(engine)['sent']==1
    monkeypatch.setattr(config,'now',lambda:DUE)
    save(client,version=1,enabled=True,targets=keys,top_count=2,timezone='UTC',run_time='04:00')
    assert delivery.tick(engine)['status']=='not_due' and len(calls)==1
    assert delivery.run_configured(engine,'one',manual=True)['status']=='window_already_claimed' and len(calls)==1


def test_unknown_transport_outcome_is_never_automatically_retried(configured_app,monkeypatch):
    client,engine,_,calls=configured_app
    keys=[row['key'] for row in get(client)['connection']['destinations']]
    save(client,enabled=True,targets=keys[:1])
    def timeout(*args,**kwargs):
        calls.append(args);raise OSError('https://api.telegram.org/bot'+TOKEN+'/sendMessage')
    monkeypatch.setattr(tg,'send',timeout)
    assert delivery.tick(engine)['unknown']==1
    assert delivery.tick(engine)['skipped']==1 and len(calls)==1
    response=client.get(ROOT+'/history')
    assert response.json()['items'][0]['status']=='unknown'
    assert TOKEN not in response.text and 'DELIVERY_UNKNOWN' in response.text


def test_concurrent_ticks_claim_one_message(configured_app):
    client,engine,_,calls=configured_app
    keys=[row['key'] for row in get(client)['connection']['destinations']]
    save(client,enabled=True,targets=keys[:1])
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(lambda _:delivery.tick(engine),range(2)))
    assert sum(value['sent'] for value in results)==1 and len(calls)==1


@pytest.mark.parametrize('period', ['previous_week', 'month_to_date'])
def test_weekly_configured_report_uses_budgeted_comment_without_network(configured_app, monkeypatch, period):
    from apps.api.models import Base
    from apps.api.ai_models import AIRouteConfig
    from apps.api.services import telegram_ai
    from apps.api.services.ai_gateway import ProviderResult
    client, engine, actor, calls = configured_app
    # Existing fixture is deliberately minimal; expand only its disposable SQLite.
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(AIRouteConfig(tenant_id='one', task_code='weekly_comment', data_class='internal', provider='local_fixture',
            model='local-test', region='local', enabled=True, timeout_seconds=1, retries=0, version=1)); db.commit()
    comment = 'Продажи по доступным площадкам без изменений. Данные загружены полностью.'
    class Model:
        name, region = 'local_fixture', 'local'
        async def invoke(self, request, model): return ProviderResult(payload={'comment': comment}, cost=Decimal(0), tokens=1)
    original = telegram_ai.comment
    monkeypatch.setattr(telegram_ai, 'comment', lambda engine, user, report: original(engine, user, report, {'local_fixture': Model()}))
    save(client, enabled=True, period=period)
    assert delivery.tick(engine)['sent'] == 2
    assert len(calls) == 2 and all(comment in body for _, _, body in calls)
    with Session(engine) as db:
        assert all(d['ai_comment'] for d in db.scalars(select(Audit.detail).where(Audit.action == delivery.ACTION)))


def test_no_historical_catchup_and_timezone_controls_schedule():
    settings=config.ReportOptions(frequency='weekly',weekday=0,run_time='07:00',timezone='Asia/Yekaterinburg')
    assert config.current_occurrence(settings,datetime(2026,11,2,1,59,tzinfo=timezone.utc)) is None
    assert config.current_occurrence(settings,datetime(2026,11,2,2,0,tzinfo=timezone.utc)) is not None
    assert config.current_occurrence(settings,datetime(2026,11,3,8,0,tzinfo=timezone.utc)) is None
    assert config.next_run(settings,datetime(2026,11,2,2,1,tzinfo=timezone.utc))=='2026-11-09T02:00:00+00:00'


def test_reporting_window_ends_yesterday_independent_of_weekly_send_day():
    settings=config.ReportOptions(frequency='weekly',weekday=2,period='previous_day',timezone='Asia/Yekaterinburg')
    assert config.until_for(settings,datetime(2026,11,4,4,0,tzinfo=timezone.utc))==date(2026,11,3)
    settings=settings.model_copy(update={'period':'last_7_days'})
    assert config.until_for(settings,datetime(2026,11,4,4,0,tzinfo=timezone.utc))==date(2026,11,3)


def test_dst_gap_and_repeated_wall_time_have_one_local_schedule_slot():
    settings=config.ReportOptions(frequency='daily',run_time='02:30',timezone='America/New_York')
    assert config.current_occurrence(settings,datetime(2026,3,8,7,0,tzinfo=timezone.utc)) is None
    assert config.current_occurrence(settings,datetime(2026,3,8,7,30,tzinfo=timezone.utc)) is not None
    assert config.next_run(settings,datetime(2026,3,8,7,0,tzinfo=timezone.utc))=='2026-03-08T07:30:00+00:00'
    repeated=config.ReportOptions(frequency='daily',run_time='01:30',timezone='America/New_York')
    assert config.next_run(repeated,datetime(2026,11,1,5,45,tzinfo=timezone.utc))=='2026-11-02T06:30:00+00:00'


def test_tenant_separation_and_connection_binding(configured_app):
    client,engine,actor,calls=configured_app;save(client,enabled=True)
    actor['tenant_id']='other'
    value=get(client)
    assert value['version']==0 and not value['connection']['ready'] and value['connection']['destinations']==[]
    assert client.get(ROOT+'/history').json()['items']==[] and not calls


@pytest.mark.parametrize('changes',[{'providers':[]},{'sections':[]},{'top_count':11},{'timezone':'No/Such_Zone'},{'run_time':'25:01'},{'targets':['-1001:7']},{'top_count':True}])
def test_invalid_configuration_never_writes(configured_app,changes):
    client,engine,_,_=configured_app
    body={**get(client)['settings'],'version':0,'request_key':str(uuid4()),**changes}
    assert client.put(ROOT,json=body).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Record))==0
