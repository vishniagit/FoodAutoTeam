"""Independent adversarial checks at bot authority and transaction boundaries."""
from datetime import timedelta
from itertools import count

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_telegram_report_settings import AT, TOKEN, configured_app as configured_app, save

from apps.api.calculation_models import CalculationRecord as Record
from apps.api.services import telegram_report_bot as bot, telegram_report_settings as config
from apps.api.workspace_models import Employee


def message(update_id,text,sender=555):
    return {'update_id':update_id,'message':{'message_id':update_id,'date':int(AT.timestamp()),
        'from':{'id':sender,'is_bot':False},'chat':{'id':sender,'type':'private'},'text':text}}


def button(response,label):
    return next(value['callback_data'] for row in response['payload']['reply_markup']['inline_keyboard']
        for value in row if value['text']==label)


def callback(update_id,data,sender=555):
    return {'update_id':update_id,'callback_query':{'id':'review-'+str(update_id),'from':{'id':sender,'is_bot':False},
        'message':{'message_id':77,'date':int(AT.timestamp()),'chat':{'id':sender,'type':'private'}},'data':data}}


@pytest.fixture
def linked(configured_app,monkeypatch):
    api,engine,actor,calls=configured_app
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','true')
    monkeypatch.setattr(bot,'now',lambda:AT)
    with Session(engine) as db:
        link=bot.issue_link(db,actor);db.commit()
    updates=count(10)
    responses=bot.handle_update(engine,'one',message(next(updates),link['command']))
    assert len(responses)==1 and responses[0]['binding_id']
    return api,engine,actor,calls,responses[0],updates


@pytest.mark.parametrize('change',['inactive','role_removed','policy_denied'])
def test_review_authority_change_between_confirmation_and_commit_blocks_save(linked,monkeypatch,change):
    _,engine,_,calls,home,updates=linked
    confirmation=bot.handle_update(engine,'one',callback(next(updates),button(home,'Сохранить…')))[0]
    data=button(confirmation,'Подтвердить сохранение')
    if change=='policy_denied':
        from apps.api.services.access_policy import calculate
        monkeypatch.setattr(bot,'resolve',lambda db,actor:calculate(actor,
            {'brands':{'mode':'all'},'categories':{'mode':'all'},'denies':['marketplace_reports.read']},1))
    else:
        with Session(engine) as db:
            employee=db.scalar(select(Employee).where(Employee.subject=='owner'))
            if change=='inactive':employee.active=False
            else:employee.roles=['finance']
            db.commit()
    replies=bot.handle_update(engine,'one',callback(next(updates),data))
    assert len(replies)==1 and 'Настройки сохранены' not in replies[0]['payload']['text']
    with Session(engine) as db:
        assert config.latest(db,'one') is None
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==config.KIND))==0
    assert not calls


def test_review_external_settings_edit_after_preview_cannot_be_overwritten(linked):
    api,engine,_,calls,home,updates=linked
    preview=bot.handle_update(engine,'one',callback(next(updates),button(home,'Предпросмотр')))[0]
    assert 'Предпросмотр без рассылки' in preview['payload']['text']
    confirmation=bot.handle_update(engine,'one',callback(next(updates),button(preview,'Сохранить…')))[0]
    data=button(confirmation,'Подтвердить сохранение')
    saved,_=save(api,title='External confirmed configuration',period='previous_day',enabled=False)
    replies=bot.handle_update(engine,'one',callback(next(updates),data))
    assert len(replies)==1 and 'Настройки изменились' in replies[0]['payload']['text']
    with Session(engine) as db:
        actual=config.latest(db,'one')
        assert actual.snapshot['version']==saved['version']==1
        assert config.options(actual).title=='External confirmed configuration'
        assert not config.options(actual).enabled
    assert not calls


@pytest.mark.parametrize('message_id',[None,True,0,-1,'77',1.5])
def test_review_malformed_callback_message_is_claimed_without_executing_action(linked,message_id):
    _,engine,_,calls,home,updates=linked
    incoming=callback(next(updates),button(home,'Сохранить…'))
    if message_id is None:incoming['callback_query']['message'].pop('message_id')
    else:incoming['callback_query']['message']['message_id']=message_id
    with Session(engine) as db:
        before=db.scalar(select(func.count()).select_from(Record).where(Record.kind==bot.DRAFT))
    replies=bot.handle_update(engine,'one',incoming)
    assert all(reply['method']!='editMessageText' for reply in replies)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==bot.DRAFT))==before
        assert db.get(Record,bot.identity(bot.UPDATE,'one',bot.bot_id(),incoming['update_id']))
        assert config.latest(db,'one') is None
    assert not calls


@pytest.mark.parametrize('scope',['foreign_chat','foreign_sender','group_chat','foreign_bot_message'])
def test_review_callback_data_is_not_authority_for_other_message_or_sender(linked,scope):
    _,engine,_,calls,home,updates=linked
    incoming=callback(next(updates),button(home,'Сохранить…'))
    query=incoming['callback_query']
    if scope=='foreign_chat':query['message']['chat']['id']=666
    elif scope=='foreign_sender':query['from']['id']=666
    elif scope=='group_chat':query['message']['chat'].update(type='supergroup',id=-1001)
    else:query['message']['from']={'id':999999,'is_bot':True}
    with Session(engine) as db:
        before=db.scalar(select(func.count()).select_from(Record).where(Record.kind==bot.DRAFT))
    replies=bot.handle_update(engine,'one',incoming)
    assert all(reply['method']!='editMessageText' for reply in replies)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==bot.DRAFT))==before
        assert config.latest(db,'one') is None
    assert not calls


def test_review_authority_revoked_after_offset_commit_suppresses_confidential_reply(linked,monkeypatch):
    _,engine,_,calls,home,updates=linked
    incoming=callback(next(updates),button(home,'Предпросмотр'))
    lease=bot.acquire_lease(engine,'one')
    assert bot.advance_offset(engine,'one',lease,incoming['update_id'],AT-timedelta(seconds=1))
    bot.release_lease(engine,'one',lease)
    actual_advance=bot.advance_offset
    def suspend_after_ack(engine,tenant,token,offset,started_at):
        value=actual_advance(engine,tenant,token,offset,started_at)
        with Session(engine) as db:
            db.scalar(select(Employee).where(Employee.subject=='owner')).active=False;db.commit()
        return value
    monkeypatch.setattr(bot,'advance_offset',suspend_after_ack)
    rpc=[]
    def transport(token,method,payload,**kwargs):
        rpc.append((method,payload))
        return [incoming] if method=='getUpdates' else True
    result=bot.tick(engine,transport=transport)
    assert result['status']=='complete' and result['handled']==1
    assert [method for method,_ in rpc]==['getUpdates','answerCallbackQuery']
    with Session(engine) as db:
        assert bot.latest(db,'one',bot.OFFSET).snapshot['offset']==incoming['update_id']+1
        assert db.get(Record,bot.identity(bot.UPDATE,'one',bot.bot_id(),incoming['update_id']))
        assert config.latest(db,'one') is None
    assert not calls


def test_review_failed_first_menu_does_not_consume_link_or_commit_partial_binding(configured_app,monkeypatch):
    _,engine,actor,calls=configured_app
    monkeypatch.setenv('TELEGRAM_REPORT_MENU_ENABLED','true')
    monkeypatch.setattr(bot,'now',lambda:AT)
    monkeypatch.setattr(config,'secret_values',lambda:{'TELEGRAM_BOT_TOKEN':TOKEN,
        'TELEGRAM_REPORT_CHAT_IDS':','.join(str(value) for value in range(100,111))})
    with Session(engine) as db:
        link=bot.issue_link(db,actor);db.commit()
    replies=bot.handle_update(engine,'one',message(901,link['command']))
    assert len(replies)==1 and '10' in replies[0]['payload']['text']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==bot.BINDING))==0
        assert db.scalar(select(func.count()).select_from(Record).where(Record.kind==bot.DRAFT))==0
        assert config.latest(db,'one') is None
    # Keep the durable input claim: a rejected input is not replayed blindly.
    assert bot.handle_update(engine,'one',message(901,link['command']))==[]
    assert not calls
