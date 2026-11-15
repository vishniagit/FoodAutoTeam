"""Payouts against bank receipts: expected from the reports, what arrived, accepted differences and mismatches."""
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4
from test_api import client,login
from test_money_v2 import seed,money
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.services.payouts_v2 import period_of


def screen(client):
    r=client.get('/v2/finance/payouts/register');assert r.status_code==200,r.text
    return r.json()


def test_received_matched_accepted_and_mismatch(client):
    end=moscow_today();wb_day=end-timedelta(days=14);oz_day=end-timedelta(days=40)
    seed([('wb','sales','123',wb_day,'sale',Decimal(1000),1,{'forPay':700}),('wb','sales','123',wb_day,'sale',Decimal(500),1,{'forPay':350}),
          ('ozon','finance','',oz_day,'unclassified',None,None,{'accrual_id':1,'total_amount':money(100)})],end-timedelta(days=60),end)
    login(client);d=screen(client)
    wb_since,wb_until=period_of('wb',wb_day);oz_since,oz_until=period_of('ozon',oz_day)
    wb=next(i for i in d['items'] if i['key']==f'wb:{wb_since}');oz=next(i for i in d['items'] if i['key']==f'ozon:{oz_since}')
    assert wb['state']=='waiting' and Decimal(wb['amount'])==1050 and oz['state']=='waiting' and d['can']['write']
    body=lambda amount,on,decision:{'amount':amount,'received_on':on.isoformat(),'bank_account':'Расчётный счёт','document':'п/п '+uuid4().hex[:6],'note':'','approval_reason':'Руководитель подтвердил отклонение' if decision=='accept' else '', 'decision':decision,'idempotency_key':str(uuid4())}
    r=client.post(f'/v2/finance/payouts/wb/{wb_since}/received',json=body('1000.00',wb_until+timedelta(days=60),'accept'));assert r.status_code==422
    r=client.post(f'/v2/finance/payouts/wb/{wb_since}/received',json=body('1000.00',wb_until+timedelta(days=3),'accept'));assert r.status_code==200,r.text
    assert r.json()['state']=='shortfall_within_tolerance'
    r=client.post(f'/v2/finance/payouts/ozon/{oz_since}/received',json=body('60.00',oz_until+timedelta(days=2),'mismatch'));assert r.status_code==200,r.text
    assert r.json()['task_created']
    d=screen(client);wb=next(i for i in d['items'] if i['key']==f'wb:{wb_since}');oz=next(i for i in d['items'] if i['key']==f'ozon:{oz_since}')
    assert wb['state']=='accepted' and Decimal(wb['difference'])==-50 and wb['receipts'][0]['bank_account']=='Расчётный счёт'
    assert oz['state']=='mismatch' and Decimal(oz['received'])==60 and d['summary']['mismatch']>=1 and 'Расчётный счёт' in d['banks']
    assert client.post(f'/v2/finance/payouts/wb/{wb_since}/received',json=body('50.00',wb_until+timedelta(days=4),'accept')).status_code==422
    login(client,'analyst');assert screen(client)['can']['write'] is False
    assert client.post(f'/v2/finance/payouts/ozon/{oz_since}/received',json=body('40.00',oz_until+timedelta(days=2),'accept')).status_code==403
