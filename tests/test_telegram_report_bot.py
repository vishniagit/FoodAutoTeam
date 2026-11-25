"""Private bot acceptance using disposable SQLite and a fake Telegram server."""
from datetime import datetime, timedelta, timezone
import json
import urllib.error

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from apps.api.role_policy_models import RolePolicy
from apps.api import security
from apps.api.access_policy_models import AccessPolicy, AccessPolicyEvidence
from apps.api.calculation_models import CalculationRecord as Record
from apps.api.local_account_models import LocalAccount
from apps.api.models import Audit, SKU
from apps.api.workspace_models import Employee
from apps.api.domains.telegram_report_bot import router
from apps.api.services import queue_health, telegram_report_bot as bot, telegram_report_settings as config, telegram_report as tg
from test_telegram_report_settings import sales

ROOT='/v2/settings/telegram-report/bot'
AT=datetime(2026,11,4,12,0,tzinfo=timezone.utc)
USER={'id':'owner','tenant_id':'one','roles':['head'],'demo':False}


@pytest.fixture
def menu(tmp_path,monkeypatch):
    engine=create_engine('sqlite:///'+str(tmp_path/'bot.db'),connect_args={'check_same_thread':False})
    for model in (SKU,Record,Audit,Employee,LocalAccount,AccessPolicy,AccessPolicyEvidence,RolePolicy):model.__table__.create(engine)
    with Session(engine) as db:
        db.add(Employee(tenant_id='one',subject='owner',name='Synthetic owner',roles=['head'],active=True));db.commit()
    actor=dict(USER);clock=[AT]
    app=FastAPI();app.state.engine=engine;app.include_router(router);app.dependency_overrides[security.actor]=lambda:actor
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','true');monkeypatch.setenv('MARKETPLACE_TENANT_ID','one')
    monkeypatch.setenv('WEB_ORIGIN','https://portal.example.test')
    monkeypatch.setattr(config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':'123456:'+('s'*35),'TELEGRAM_REPORT_CHAT_IDS':'42,-1001:7'})
    monkeypatch.setattr(bot,'now',lambda:clock[0]);monkeypatch.setattr(config,'now',lambda:clock[0])
    monkeypatch.setattr(tg.money_v2,'sales',sales)
    monkeypatch.setattr(tg,'call',lambda *_a,**_k:pytest.fail('Telegram network is forbidden'))
    with TestClient(app) as client:yield client,engine,actor,clock
    engine.dispose()


def message(update_id,text,sender=42,*,private=True,date=AT):
    return {'update_id':update_id,'message':{'message_id':update_id,'date':int(date.timestamp()),
        'from':{'id':sender,'is_bot':False},'chat':{'id':sender if private else -1001,'type':'private' if private else 'supergroup'},'text':text}}


def click(update_id,data,sender=42):
    return {'update_id':update_id,'callback_query':{'id':'query-'+str(update_id),'from':{'id':sender,'is_bot':False},'data':data,
        'message':{'message_id':700,'date':int(AT.timestamp()),'chat':{'id':sender,'type':'private'}}}}


def button(reply,label):
    return next(item['callback_data'] for row in reply['payload']['reply_markup']['inline_keyboard'] for item in row if item['text']==label)


def run(engine,update):
    replies=bot.handle_update(engine,'one',update)
    assert replies,replies
    return replies[-1]


def link(menu,update_id=1,sender=42):
    client,engine,_,_=menu
    response=client.post(ROOT+'/link');assert response.status_code==200,response.text
    value=response.json();reply=run(engine,message(update_id,value['command'],sender))
    assert reply['payload'].get('reply_markup'),reply
    return value,reply


def count(engine,kind):
    with Session(engine) as db:return db.scalar(select(func.count()).select_from(Record).where(Record.kind==kind))


class FakeTelegram:
    def __init__(self):self.updates=[];self.calls=[];self.fail_reply=False
    def __call__(self,_token,method,payload,**_options):
        self.calls.append((method,json.loads(json.dumps(payload))))
        if method=='getUpdates':
            if payload['offset']==-1:return self.updates[-1:]
            return [row for row in self.updates if row['update_id']>=payload['offset']][:payload['limit']]
        if self.fail_reply and method in {'sendMessage','editMessageText'}:
            self.fail_reply=False;raise TimeoutError('Synthetic ambiguous response')
        return {'message_id':700} if method!='answerCallbackQuery' else True


def test_portal_link_is_hashed_single_use_and_sends_nothing(menu):
    client,engine,_,_=menu
    response=client.post(ROOT+'/link');assert response.status_code==200,response.text
    value=response.json();assert value['expires_in']==600 and len(value['code'])==32
    with Session(engine) as db:
        records=list(db.scalars(select(Record)))
        assert value['code'] not in str([row.snapshot for row in records])
        assert value['code'] not in str(list(db.scalars(select(Audit.detail))))
    reply=run(engine,message(1,value['command']))
    assert reply['binding_id'] and count(engine,config.KIND)==0
    status=client.get(ROOT).json();assert status['linked'] and status['linked_label']=='Личный чат …42'
    assert '-1001:7' not in json.dumps(status) and '123456:' not in json.dumps(status)
    again=run(engine,message(2,value['command']))
    assert 'уже использован' in again['payload']['text'] and count(engine,bot.BINDING)==1


def test_new_code_expiry_revoke_and_all_prior_draft_buttons(menu):
    client,engine,_,clock=menu
    old=client.post(ROOT+'/link').json();new=client.post(ROOT+'/link').json()
    assert 'заменён' in run(engine,message(1,old['command']))['payload']['text']
    clock[0]+=timedelta(minutes=11)
    assert 'истёк' in run(engine,message(2,new['command']))['payload']['text']
    _,reply=link(menu,3)
    pending=client.post(ROOT+'/link').json()
    assert client.post(ROOT+'/revoke').json()['linked'] is False
    assert 'отозван' in run(engine,message(4,pending['command']))['payload']['text']
    response=run(engine,click(5,button(reply,'Сценарий')))
    assert not response['payload'].get('reply_markup') and count(engine,config.KIND)==0


def test_legacy_scenario_menu_preview_and_explicit_save_preserve_live_delivery(menu):
    _,engine,_,_=menu
    _,reply=link(menu)
    assert 'Рассылка: включена' in reply['payload']['text'] and 'Получателей: 2' in reply['payload']['text']
    reply=run(engine,click(2,button(reply,'Сценарий')))
    reply=run(engine,click(3,button(reply,'Неделя к неделе')))
    assert count(engine,config.KIND)==0 and 'Предыдущая неделя' in reply['payload']['text']
    reply=run(engine,click(4,button(reply,'Предпросмотр')))
    assert 'Предпросмотр без рассылки' in reply['payload']['text'] and count(engine,config.KIND)==0
    reply=run(engine,click(5,button(reply,'Сохранить…')))
    assert count(engine,config.KIND)==0 and 'Рассылка: включена' in reply['payload']['text']
    commit=click(6,button(reply,'Подтвердить сохранение'))
    result=run(engine,commit);assert 'Настройки сохранены' in result['payload']['text']
    assert bot.handle_update(engine,'one',commit)==[]
    stale=run(engine,click(7,button(reply,'Подтвердить сохранение')))
    assert 'устарела' in stale['payload']['text'] and count(engine,config.KIND)==1
    with Session(engine) as db:
        saved=config.latest(db,'one');options=config.options(saved)
        assert options.enabled and len(options.targets)==2 and options.period=='previous_week'
        assert options.comparison_mode=='previous_period' and options.frequency=='weekly'
        assert saved.snapshot['owner_subject']=='owner' and config.owner_actor(db,saved)['id']=='owner'
        assert config.next_run(options) is not None


def test_volume_returns_recipients_monthly_and_time_are_editable_drafts(menu):
    _,engine,_,_=menu
    _,reply=link(menu)
    reply=run(engine,click(2,button(reply,'Состав данных')))
    reply=run(engine,click(3,button(reply,'○ Количество продаж')))
    reply=run(engine,click(4,button(reply,'○ Возвраты')))
    reply=run(engine,click(5,button(reply,'← Главное меню')))
    reply=run(engine,click(6,button(reply,'Расписание')))
    reply=run(engine,click(7,button(reply,'Раз в месяц')))
    reply=run(engine,click(8,button(reply,'День месяца +1')))
    reply=run(engine,click(9,button(reply,'Время +15 минут')))
    reply=run(engine,click(10,button(reply,'← Главное меню')))
    reply=run(engine,click(11,button(reply,'Получатели')))
    reply=run(engine,click(12,button(reply,'✓ Группа …1001 · тема …7')))
    with Session(engine) as db:
        draft=bot.latest(db,'one',bot.DRAFT).snapshot['settings']
        assert draft['sections']==['total','channels','leaders','volume','returns']
        assert draft['frequency']=='monthly' and draft['monthday']==2 and draft['run_time']=='07:15'
        assert len(draft['targets'])==1 and draft['enabled']
        assert config.latest(db,'one') is None


def test_unknown_private_sender_and_groups_receive_no_report_data(menu):
    _,engine,_,_=menu
    private=run(engine,message(1,'/settings',99))
    assert 'Свяжите личный вход' in private['payload']['text'] and 'portal.example.test' in private['payload']['text']
    assert not private['payload'].get('reply_markup')
    group=run(engine,message(2,'/reports',99,private=False))
    assert 'личном чате' in group['payload']['text'] and not group['payload'].get('reply_markup')
    assert count(engine,bot.DRAFT)==0 and count(engine,config.KIND)==0


def test_foreign_buttons_old_buttons_and_configuration_cas_are_rejected(menu):
    _,engine,_,_=menu
    _,reply=link(menu)
    data=button(reply,'Сценарий')
    assert not run(engine,click(2,data,sender=99))['payload'].get('reply_markup')
    run(engine,click(3,data))
    assert 'устарела' in run(engine,click(4,data))['payload']['text']
    reply=run(engine,message(5,'/reports'))
    with Session(engine) as db:
        config.save(db,USER,config.SaveSettings(version=0,request_key='c6b23575-2a0d-4ce4-b442-599e95a07549'))
        db.commit()
    response=run(engine,click(6,button(reply,'Сценарий')))
    assert 'Настройки изменились' in response['payload']['text'] and count(engine,config.KIND)==1


def test_current_employee_local_account_and_acl_are_checked_on_every_action(menu):
    client,engine,actor,_=menu
    with Session(engine) as db:
        local=LocalAccount(tenant_id='one',login='synthetic',roles=['head'],active=True,password_hash='synthetic')
        db.add(local);db.flush();subject='local:'+local.id
        db.add(Employee(tenant_id='one',subject=subject,name='Synthetic local',roles=['head'],active=True));db.commit();local_id=local.id
    actor['id']=subject
    _,reply=link(menu)
    with Session(engine) as db:db.get(LocalAccount,local_id).active=False;db.commit()
    response=run(engine,click(2,button(reply,'Предпросмотр')))
    assert 'деактивирована' in response['payload']['text'] and not response['payload'].get('reply_markup')
    assert client.get(ROOT).status_code==403 and count(engine,config.KIND)==0


@pytest.mark.parametrize('after',['link','save'])
def test_a_late_menu_rejection_rolls_back_binding_and_config_before_claim(menu,monkeypatch,after):
    client,engine,_,_=menu
    if after=='link':
        value=client.post(ROOT+'/link').json();update=message(1,value['command']);expected=bot.BINDING
    else:
        _,reply=link(menu);reply=run(engine,click(2,button(reply,'Сохранить…')))
        update=click(3,button(reply,'Подтвердить сохранение'));expected=config.KIND
    monkeypatch.setattr(bot,'new_draft',lambda *_a,**_k:(_ for _ in ()).throw(HTTPException(422,'Synthetic late screen rejection')))
    reply=run(engine,update)
    assert 'Synthetic late screen rejection' in reply['payload']['text']
    assert count(engine,expected)==0
    assert bot.handle_update(engine,'one',update)==[]


def test_opt_in_poll_starts_at_tail_and_uses_durable_offsets_without_catching_up(menu):
    client,engine,_,_=menu;fake=FakeTelegram()
    fake.updates=[message(1,'/start',99,date=AT-timedelta(hours=5))]
    assert bot.tick(engine,transport=fake)['status']=='initialized'
    assert [method for method,_ in fake.calls]==['getUpdates']
    value=client.post(ROOT+'/link').json();fake.updates.append(message(2,value['command']))
    assert bot.tick(engine,transport=fake)['handled']==1
    menu_reply=next(payload for method,payload in fake.calls if method=='sendMessage')
    fake.updates.append(click(3,button({'payload':menu_reply},'Сохранить…')))
    assert bot.tick(engine,transport=fake)['handled']==1
    confirmation=next(payload for method,payload in reversed(fake.calls) if method=='editMessageText')
    fake.updates.append(click(4,button({'payload':confirmation},'Подтвердить сохранение')))
    fake.fail_reply=True
    assert bot.tick(engine,transport=fake)['reply_unknown']==1 and count(engine,config.KIND)==1
    previous_calls=len(fake.calls);assert bot.tick(engine,transport=fake)['handled']==0
    assert all(method=='getUpdates' for method,_ in fake.calls[previous_calls:])
    assert all(payload['allowed_updates']==['message','callback_query'] for method,payload in fake.calls if method=='getUpdates')
    with Session(engine) as db:assert bot.latest(db,'one',bot.OFFSET).snapshot['offset']==5


def test_disabled_menu_and_lease_competition_never_consume_updates(menu,monkeypatch):
    _,engine,_,_=menu;fake=FakeTelegram()
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','false')
    assert bot.tick(engine,transport=fake)['status']=='disabled' and fake.calls==[]
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','true')
    lease=bot.acquire_lease(engine,'one')
    assert lease and bot.acquire_lease(engine,'one') is None
    assert bot.tick(engine,transport=fake)['status']=='leased' and fake.calls==[]
    bot.release_lease(engine,'one',lease)
    assert bot.tick(engine,transport=fake)['status']=='initialized'


def test_flag_file_is_literal_and_environment_overrides_without_reading_other_keys(menu,tmp_path,monkeypatch):
    monkeypatch.setattr(config,'ROOT',tmp_path);monkeypatch.delenv('TELEGRAM_REPORT_MENU_ENABLED')
    (tmp_path/'.env.telegram').write_text('OTHER=do_not_execute\nTELEGRAM_REPORT_MENU_ENABLED=true\n')
    assert bot.menu_enabled()
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','false');assert not bot.menu_enabled()


def test_demo_and_wrong_tenant_cannot_link_even_when_the_bot_is_ready(menu):
    client,engine,actor,_=menu
    actor['demo']=True;assert client.post(ROOT+'/link').status_code==403
    actor['demo']=False;actor['tenant_id']='other'
    assert client.post(ROOT+'/link').status_code==403
    with pytest.raises(HTTPException):bot.handle_update(engine,'other',message(1,'/settings'))
    assert count(engine,bot.BINDING)==0


def test_without_a_live_legacy_delivery_presets_do_not_enable_one(menu,monkeypatch):
    _,engine,_,_=menu
    monkeypatch.setattr(config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':'123456:'+('s'*35),'TELEGRAM_REPORT_CHAT_IDS':''})
    _,reply=link(menu)
    assert 'Рассылка: выключена' in reply['payload']['text']
    reply=run(engine,click(2,button(reply,'Сценарий')))
    reply=run(engine,click(3,button(reply,'Неделя к неделе')))
    reply=run(engine,click(4,button(reply,'Сохранить…')))
    run(engine,click(5,button(reply,'Подтвердить сохранение')))
    with Session(engine) as db:
        options=config.options(config.latest(db,'one'))
        assert not options.enabled and options.targets==[] and options.period=='previous_week'


def test_monthly_confirmation_describes_the_period_that_will_be_sent_next(menu):
    options=config.ReportOptions(enabled=True,period='previous_month',frequency='monthly',monthday=1,timezone='Europe/Moscow')
    text=bot.summary(options.model_dump(mode='json'))
    assert 'Ближайший отправляемый период: 2026-11-01 — 2026-11-30' in text
    assert 'Следующий запуск: 2026-12-01 07:00 · Europe/Moscow' in text
    current=tg.report_window(config.until_for(options),period=options.period,comparison_mode=options.comparison_mode)
    assert str(current.since)=='2026-10-01' and str(current.until)=='2026-10-31'


def test_first_poll_never_consumes_a_historical_link_as_a_new_binding(menu):
    client,engine,_,_=menu;fake=FakeTelegram()
    value=client.post(ROOT+'/link').json()
    fake.updates=[message(1,value['command'],date=AT-timedelta(minutes=1))]
    assert bot.tick(engine,transport=fake)['status']=='initialized'
    assert count(engine,bot.BINDING)==0
    fake.updates.append(message(2,value['command']))
    assert bot.tick(engine,transport=fake)['handled']==1
    assert count(engine,bot.BINDING)==1


def test_telegram_sender_above_52bits_is_not_a_link_authority(menu):
    client,engine,_,_=menu
    value=client.post(ROOT+'/link').json()
    assert bot.handle_update(engine,'one',message(1,value['command'],2**52))==[]
    assert count(engine,bot.BINDING)==0


@pytest.mark.parametrize('status,code',[(401,'TELEGRAM_UNAUTHORIZED'),(403,'TELEGRAM_FORBIDDEN'),(409,'TELEGRAM_CONFLICT'),(429,'TELEGRAM_RATE_LIMIT'),(500,'TELEGRAM_HTTP_ERROR')])
def test_poll_error_diagnostics_never_include_provider_description_or_token(menu,status,code):
    _,engine,_,_=menu
    def fail(*_args,**_kwargs):raise tg.TelegramError(status,'token=private phone=secret',60)
    result=bot.tick(engine,transport=fail)
    assert result['status']=='telegram_unavailable' and result['diagnostic_code']==code and result['error_code']==status
    assert 'private' not in str(result) and 'secret' not in str(result)
    if status==429:
        calls=[]
        assert bot.tick(engine,transport=lambda *_args,**_kwargs:calls.append(True))['status']=='cooldown'
        assert calls==[]


def test_poll_timeout_has_distinct_safe_diagnostic(menu,monkeypatch):
    _,engine,_,_=menu
    def timeout(*_args,**_kwargs):raise TimeoutError('https://private-token/api')
    result=bot.tick(engine,transport=timeout)
    # A single lost poll is retried by the next cycle and is not a failed stage.
    assert result['status']=='network_retry' and result['diagnostic_code']=='NETWORK_TIMEOUT'
    assert 'private' not in str(result)
    assert queue_health.stage_observation('telegram_menu',result,datetime.now(timezone.utc),datetime.now(timezone.utc))['status']=='waiting'
    later=datetime.now(timezone.utc)+timedelta(seconds=bot.NETWORK_GRACE_SECONDS+1)
    monkeypatch.setattr(bot,'now',lambda:later)
    result=bot.tick(engine,transport=timeout)
    assert result['status']=='poll_failed' and result['diagnostic_code']=='NETWORK_TIMEOUT'
    observed=queue_health.stage_observation('telegram_menu',result,later,later)
    assert observed['status']=='failed' and observed['error_code']=='NETWORK_TIMEOUT'


def test_poll_network_outage_clock_resets_after_success(menu,monkeypatch):
    _,engine,_,_=menu
    def refused(*_args,**_kwargs):raise urllib.error.URLError(ConnectionRefusedError('refused'))
    assert bot.tick(engine,transport=refused)['status']=='network_retry'
    assert bot.tick(engine,transport=lambda *_args,**_kwargs:[])['status'] in {'initialized','complete'}
    later=datetime.now(timezone.utc)+timedelta(seconds=bot.NETWORK_GRACE_SECONDS+1)
    monkeypatch.setattr(bot,'now',lambda:later)
    result=bot.tick(engine,transport=refused)
    assert result['status']=='network_retry' and result['diagnostic_code']=='NETWORK_ERROR'
