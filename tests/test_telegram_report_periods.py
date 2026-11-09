"""Shared Telegram scenarios, calendar windows and duplicate-safe monthly slots."""
from datetime import date, datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from test_api import client as client
from test_telegram_report import sale, seed
from test_telegram_report_settings import ROOT, configured_app as configured_app, get, save

from apps.api.calculation_models import CalculationRecord as Record
from apps.api.main import app
from apps.api.services import telegram_report as tg, telegram_report_settings as config, telegram_report_delivery as delivery
from apps.worker import telegram_report as cli


@pytest.mark.parametrize(('period','mode','anchor','expected'),[
    ('month_to_date','auto','2026-03-31',('2026-03-01','2026-03-31','2026-02-01','2026-02-28')),
    ('month_to_date','auto','2028-03-31',('2028-03-01','2028-03-31','2028-02-01','2028-02-29')),
    ('month_to_date','auto','2026-01-04',('2026-01-01','2026-01-04','2025-12-01','2025-12-04')),
    ('previous_week','auto','2026-11-03',('2026-10-26','2026-11-01','2026-10-19','2026-10-25')),
    ('previous_week','previous_period','2026-11-01',('2026-10-26','2026-11-01','2026-10-19','2026-10-25')),
    ('previous_week','auto','2026-01-03',('2025-12-22','2025-12-28','2025-12-15','2025-12-21')),
    ('last_7_days','auto','2026-11-03',('2026-10-28','2026-11-03','2026-10-21','2026-10-27')),
    ('previous_day','auto','2026-11-03',('2026-11-03','2026-11-03','2026-11-02','2026-11-02')),
    ('previous_day','previous_week','2026-11-03',('2026-11-03','2026-11-03','2026-10-27','2026-10-27')),
    ('previous_month','auto','2026-11-03',('2026-10-01','2026-10-31','2026-09-01','2026-09-30')),
    ('previous_month','previous_period','2026-10-31',('2026-10-01','2026-10-31','2026-09-01','2026-09-30')),
    ('previous_month','previous_period','2026-12-31',('2026-12-01','2026-12-31','2026-11-01','2026-11-30')),
    ('previous_month','previous_month','2026-03-01',('2026-02-01','2026-02-28','2026-01-01','2026-01-31')),
    ('previous_month','previous_year','2028-02-29',('2028-02-01','2028-02-29','2027-02-01','2027-02-28')),
    ('previous_month','previous_year','2029-02-28',('2029-02-01','2029-02-28','2028-02-01','2028-02-29')),
    ('month_to_date','previous_year','2028-02-29',('2028-02-01','2028-02-29','2027-02-01','2027-02-28')),
    ('month_to_date','previous_period','2026-11-03',('2026-11-01','2026-11-03','2026-10-29','2026-10-31')),
    ('last_7_days','previous_month','2026-03-31',('2026-03-25','2026-03-31','2026-02-25','2026-02-28')),
])
def test_calendar_window_and_comparison(period,mode,anchor,expected):
    window=tg.report_window(date.fromisoformat(anchor),period=period,comparison_mode=mode)
    assert tuple(str(getattr(window,key)) for key in ('since','until','previous_since','previous_until'))==expected
    assert window.since<=window.until and window.previous_since<=window.previous_until


def test_calendar_windows_are_stable_when_used_as_explicit_cli_end():
    for period in ('previous_month','previous_week'):
        for anchor in (date(2026,11,3),date(2026,12,31),date(2028,3,1)):
            first=tg.report_window(anchor,period=period)
            canonical=tg.report_window(first.until,period=period)
            assert canonical==first


def test_presets_are_authorized_draft_patches_without_database_or_recipient_changes(configured_app):
    api,engine,actor,calls=configured_app
    response=api.get(ROOT+'/presets')
    assert response.status_code==200,response.text
    items=response.json()['items']
    assert len(items)==7 and len({row['id'] for row in items})==7
    assert {row['id'] for row in items if row['popular']}=={'weekly_comparison','daily_week_comparison','monthly_comparison'}
    for row in items:
        assert not {'enabled','targets','providers','timezone','run_time'}&row['settings'].keys()
        draft={**get(api)['settings'],**row['settings']}
        assert not config.ReportOptions.model_validate(draft).enabled
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Record))==0
    actor['roles']=['viewer']
    assert api.get(ROOT+'/presets').status_code==403
    assert not calls


def test_preview_next_run_uses_unsaved_monthly_draft_without_enabling_delivery(configured_app,monkeypatch):
    api,engine,_,calls=configured_app
    monkeypatch.setattr(config,'now',lambda:datetime(2026,11,3,10,tzinfo=timezone.utc))
    settings={**get(api)['settings'],'enabled':True,'frequency':'monthly','monthday':31,'timezone':'UTC'}
    response=api.post(ROOT+'/preview',json={'version':0,'settings':settings,'until':'2026-11-01'})
    assert response.status_code==200,response.text
    assert response.json()['next_run_at']=='2026-11-30T07:00:00+00:00'
    assert not get(api)['settings']['enabled'] and not calls
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Record))==0


@pytest.mark.parametrize(('identity','expected'),[
    ('legacy_month_to_date',('2026-11-01','2026-11-03','2026-10-01','2026-10-03')),
    ('weekly_comparison',('2026-10-26','2026-11-01','2026-10-19','2026-10-25')),
    ('rolling_7_days',('2026-10-28','2026-11-03','2026-10-21','2026-10-27')),
    ('daily_comparison',('2026-11-03','2026-11-03','2026-11-02','2026-11-02')),
    ('daily_week_comparison',('2026-11-03','2026-11-03','2026-10-27','2026-10-27')),
    ('monthly_comparison',('2026-10-01','2026-10-31','2026-09-01','2026-09-30')),
    ('yearly_comparison',('2026-11-01','2026-11-03','2025-11-01','2025-11-03')),
])
def test_each_preset_preview_has_explicit_ranges_and_never_sends(configured_app,monkeypatch,identity,expected):
    from apps.api import models
    api,engine,_,calls=configured_app
    monkeypatch.setattr(models,'now',lambda:datetime(2026,11,4,10,tzinfo=timezone.utc))
    preset=next(row for row in api.get(ROOT+'/presets').json()['items'] if row['id']==identity)
    settings={**get(api)['settings'],**preset['settings'],'providers':['wb']}
    response=api.post(ROOT+'/preview',json={'version':0,'settings':settings,'until':'2026-11-03'})
    assert response.status_code==200,response.text
    value=response.json()
    assert tuple(value[key] for key in ('since','until','previous_since','previous_until'))==expected
    assert value['comparison_mode']!='auto' and value['comparison_enabled']
    assert value['external_messages_sent']==value['ai_calls']==0 and not calls
    if identity=='yearly_comparison':assert '2026' in value['text'] and '2025' in value['text']
    if identity=='weekly_comparison':assert '26 октября – 1 ноября' in value['text']
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Record))==0


def test_disabled_comparison_does_not_query_or_require_previous_sources(configured_app,monkeypatch):
    api,_,_,calls=configured_app
    queried=[]
    def current_only(db,user,since,until):
        queried.append((since,until))
        assert (str(since),str(until))==('2026-11-01','2026-11-01')
        return {'since':str(since),'until':str(until),'products':[],
            'providers':[{'provider':'wb','complete':True,'current':{'net':'0'}}]}
    monkeypatch.setattr(tg.money_v2,'sales',current_only)
    options={**get(api)['settings'],'providers':['wb'],'comparison':False}
    response=api.post(ROOT+'/preview',json={'version':0,'settings':options,'until':'2026-11-01'})
    assert response.status_code==200,response.text
    assert response.json()['complete'] and not response.json()['comparison_enabled']
    assert 'Сравнение' not in response.json()['text']
    assert len(queried)==1 and not calls


@pytest.mark.parametrize(('at','monthday','expected'),[
    ('2026-01-31T07:01:00+00:00',31,'2026-02-28T07:00:00+00:00'),
    ('2028-01-31T07:01:00+00:00',31,'2028-02-29T07:00:00+00:00'),
    ('2026-12-31T07:01:00+00:00',31,'2027-01-31T07:00:00+00:00'),
    ('2026-11-01T07:01:00+00:00',1,'2026-12-01T07:00:00+00:00'),
])
def test_monthly_next_run_clamps_short_months_and_year_boundary(at,monthday,expected):
    options=config.ReportOptions(frequency='monthly',monthday=monthday,timezone='UTC')
    assert config.next_run(options,datetime.fromisoformat(at))==expected


def test_monthly_slot_uses_local_calendar_and_has_no_historical_catchup():
    options=config.ReportOptions(frequency='monthly',monthday=31,timezone='Asia/Yekaterinburg')
    assert config.current_occurrence(options,datetime(2026,2,28,1,59,tzinfo=timezone.utc)) is None
    assert config.current_occurrence(options,datetime(2026,2,28,2,tzinfo=timezone.utc)) is not None
    assert config.current_occurrence(options,datetime(2026,3,1,2,tzinfo=timezone.utc)) is None
    assert config.next_run(options,datetime(2026,3,1,2,tzinfo=timezone.utc))=='2026-03-31T02:00:00+00:00'


def test_monthly_dst_gap_and_fold_use_one_wall_slot():
    options=config.ReportOptions(frequency='monthly',monthday=8,run_time='02:30',timezone='America/New_York')
    assert config.next_run(options,datetime(2026,3,1,tzinfo=timezone.utc))=='2026-03-08T07:30:00+00:00'
    assert config.current_occurrence(options,datetime(2026,3,8,7,tzinfo=timezone.utc)) is None
    assert config.current_occurrence(options,datetime(2026,3,8,7,30,tzinfo=timezone.utc)) is not None
    options=options.model_copy(update={'monthday':1,'run_time':'01:30'})
    assert config.next_run(options,datetime(2026,11,1,5,45,tzinfo=timezone.utc))=='2026-12-01T06:30:00+00:00'


@pytest.mark.parametrize(('at','period','expected_since','expected_until'),[
    ('2026-11-01T07:00:00+00:00','previous_month','2026-10-01','2026-10-31'),
    ('2027-01-01T07:00:00+00:00','previous_month','2026-12-01','2026-12-31'),
    ('2026-11-02T07:00:00+00:00','previous_week','2026-10-26','2026-11-01'),
])
def test_scheduled_report_anchor_and_actual_window_align(at,period,expected_since,expected_until):
    options=config.ReportOptions(period=period,frequency='monthly' if period=='previous_month' else 'weekly',timezone='UTC')
    clock=datetime.fromisoformat(at)
    assert config.current_occurrence(options,clock) is not None
    window=tg.report_window(config.until_for(options,clock),period=options.period)
    assert (str(window.since),str(window.until))==(expected_since,expected_until)


@pytest.mark.parametrize('changes',[
    {'monthday':0},{'monthday':32},{'monthday':True},{'monthday':1.0},
    {'comparison_mode':'last_year'},{'period':'this_week'},{'frequency':'yearly'},
])
def test_invalid_new_options_do_not_create_configuration(configured_app,changes):
    api,engine,_,calls=configured_app
    body={**get(api)['settings'],**changes,'version':0,'request_key':str(uuid4())}
    assert api.put(ROOT,json=body).status_code==422
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(Record))==0
    assert not calls


def test_old_options_get_auto_comparison_and_monthday_defaults():
    old=config.ReportOptions().model_dump(exclude={'comparison_mode','monthday'})
    value=config.ReportOptions.model_validate(old)
    assert value.comparison_mode=='auto' and value.monthday==1 and value.frequency=='weekly'
    assert tg.report_window(date(2026,11,3),period=value.period,comparison_mode=value.comparison_mode)==tg.report_window(date(2026,11,3))


def test_closed_month_key_survives_schedule_recipient_and_comparison_edits(configured_app,monkeypatch):
    api,engine,_,calls=configured_app
    monkeypatch.setattr(config,'now',lambda:datetime(2026,10,31,8,tzinfo=timezone.utc))
    keys=[row['key'] for row in get(api)['connection']['destinations']]
    save(api,enabled=True,targets=keys[:1],period='previous_month',frequency='monthly',timezone='UTC')
    first=delivery.run_configured(engine,'one',at=datetime(2026,11,1,8,tzinfo=timezone.utc))
    assert first['sent']==1 and len(calls)==1
    with Session(engine) as db:
        claim=db.scalar(select(Record).where(Record.kind==config.CLAIM_KIND,Record.snapshot['entry_kind'].as_string()=='target'))
        assert claim.snapshot['until']=='2026-10-31' and claim.snapshot['since']=='2026-10-01'
    monkeypatch.setattr(config,'now',lambda:datetime(2026,11,1,8,tzinfo=timezone.utc))
    save(api,version=1,enabled=True,targets=keys,period='previous_month',frequency='monthly',monthday=2,
        comparison_mode='previous_year',timezone='Europe/Moscow')
    second=delivery.run_configured(engine,'one',at=datetime(2026,11,2,8,tzinfo=timezone.utc))
    assert second['status']=='window_already_claimed' and len(calls)==1
    assert delivery.run_configured(engine,'one',until_override=date(2026,10,31),manual=True)['status']=='window_already_claimed'
    assert len(calls)==1


def test_closed_week_key_prevents_second_send_after_weekday_change(configured_app,monkeypatch):
    api,engine,_,calls=configured_app
    keys=[row['key'] for row in get(api)['connection']['destinations']]
    save(api,enabled=True,targets=keys[:1],period='previous_week')
    assert delivery.run_configured(engine,'one',at=datetime(2026,11,2,4,30,tzinfo=timezone.utc))['sent']==1
    monkeypatch.setattr(config,'now',lambda:datetime(2026,11,2,5,tzinfo=timezone.utc))
    save(api,version=1,enabled=True,targets=keys,period='previous_week',weekday=2)
    assert delivery.run_configured(engine,'one',at=datetime(2026,11,4,5,tzinfo=timezone.utc))['status']=='window_already_claimed'
    assert len(calls)==1


def test_monthly_cli_preview_keeps_explicit_month_end_without_sending(configured_app,monkeypatch,capsys):
    api,_,_,calls=configured_app
    save(api,period='previous_month',frequency='monthly')
    monkeypatch.setattr(cli,'require_current_schema',lambda engine:None)
    monkeypatch.setattr('sys.argv',['telegram_report','preview','--until','2026-10-31'])
    assert cli.main()==0
    text=capsys.readouterr().out
    assert '1–31 октября' in text and '1–30 сентября' in text
    assert not calls


def test_weekly_math_uses_real_sales_returns_and_closed_week_boundaries(client):
    account,*_=seed(wb=100,ozon=50,october=200)
    with Session(app.state.engine) as db:
        sale(db,account,'123',date(2026,10,6),50,'weekly-review-return','return')
        sale(db,account,'123',date(2026,9,20),999999,'outside-either-week')
        db.commit()
        value=tg.report(db,'demo',date(2026,10,11),settings=config.ReportOptions(period='previous_week',providers=['wb','ozon']))
    assert (value['since'],value['until'],value['previous_since'],value['previous_until'])==('2026-10-05','2026-10-11','2026-09-28','2026-10-04')
    assert value['complete']
    assert value['channels'][0]['now']==1350 and value['channels'][0]['before']==1100
    assert value['total']['now']==1700 and value['total']['before']==1450 and value['total']['change']==17.2
    assert value['metrics']['volume']['now']==14  # Marketplace sales units, before returns.
    assert value['metrics']['returns']['quantity']['now']==1
    assert value['metrics']['returns']['amount']['now']==50


def test_opt_in_volume_and_returns_use_selected_complete_marketplace_sources(monkeypatch):
    def sales(db,user,since,until):
        current=until.month==11
        amounts=[('wb',10,2,'200'),('ozon',5,0,'0')] if current else [('wb',8,1,'100'),('ozon',2,0,'0')]
        providers=[{'provider':provider,'complete':True,'current':{'net':'500','units':units,'returns':returns,'returns_amount':amount}}
            for provider,units,returns,amount in amounts]
        providers.append({'provider':'ym','complete':False,'current':{'net':'9999','units':9999,'returns':9999,'returns_amount':'9999'}})
        return {'since':str(since),'until':str(until),'providers':providers,'products':[]}
    monkeypatch.setattr(tg.money_v2,'sales',sales)
    settings=config.ReportOptions(providers=['wb','ozon'],sections=['volume','returns'])
    value=tg.report(None,'one',date(2026,11,3),settings=settings)
    assert value['complete']
    assert value['metrics']['volume']=={'now':15,'before':10,'change':50}
    assert value['metrics']['returns']['quantity']=={'now':2,'before':1,'change':100}
    assert value['metrics']['returns']['amount']=={'now':200,'before':100,'change':100}
    text=tg.plain_html(value)
    assert '15 ед. площадок ↑ 50% (до возвратов)' in text
    assert 'Возвраты — 200 ₽ ↑ 100%; 2 ед. площадок ↑ 100%' in text
    assert '9999' not in text


def test_missing_volume_and_return_fields_stay_unknown_without_fake_zero(monkeypatch):
    monkeypatch.setattr(tg.money_v2,'sales',lambda db,user,since,until:{'since':str(since),'until':str(until),
        'providers':[{'provider':'wb','complete':True,'current':{'net':'100'}}],'products':[]})
    value=tg.report(None,'one',date(2026,11,3),settings=config.ReportOptions(providers=['wb'],sections=['volume','returns']))
    assert not value['complete'] and value['metrics']['volume']['now'] is None
    assert value['metrics']['returns']['quantity']['now'] is None and value['metrics']['returns']['amount']['now'] is None
    text=tg.plain_html(value)
    assert 'Количество продаж — нет данных' in text and 'Возвраты — нет данных; нет данных' in text
    assert '0 ₽' not in text and '0 ед.' not in text


def test_current_zero_metrics_and_disabled_comparison_are_valid_without_history(monkeypatch):
    calls=[]
    def sales(db,user,since,until):
        calls.append((since,until))
        return {'since':str(since),'until':str(until),'providers':[{'provider':'wb','complete':True,
            'current':{'net':'0','units':0,'returns':0,'returns_amount':'0'}}],'products':[]}
    monkeypatch.setattr(tg.money_v2,'sales',sales)
    value=tg.report(None,'one',date(2026,11,3),settings=config.ReportOptions(providers=['wb'],sections=['volume','returns'],comparison=False))
    assert value['complete'] and len(calls)==1
    assert value['metrics']['volume']=={'now':0,'before':None,'change':None}
    assert value['metrics']['returns']['amount']=={'now':0,'before':None,'change':None}
    text=tg.plain_html(value)
    assert '0 ед. площадок' in text and '0 ₽' in text
    assert 'Сравнение' not in text and 'нет сравнения' not in text


@pytest.mark.parametrize(('since','until','include_year','expected'),[
    ('2026-10-26','2026-11-01',False,'26 октября – 1 ноября'),
    ('2025-12-29','2026-01-04',False,'29 декабря 2025 – 4 января 2026'),
    ('2026-11-03','2026-11-03',False,'3 ноября'),
    ('2026-11-01','2026-11-03',True,'1–3 ноября 2026'),
])
def test_period_text_preserves_months_years_and_single_day(since,until,include_year,expected):
    assert tg.period(since,until,include_year=include_year)==expected
