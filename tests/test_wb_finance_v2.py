"""Fully loaded WB settlement reports, exact arithmetic and private exports."""
import csv
from datetime import timedelta
from decimal import Decimal
from io import StringIO
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from test_money_v2 import seed
from apps.api.main import app
from apps.api.models import SKU
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job, MarketplacePage as Page
from apps.api.services.marketplace_reports import today
from apps.api.services.wb_finance_math import split

DAY=today()-timedelta(days=1)


def row(identity=1, **values):
    return {'rrdId':identity,'reportId':101,'dateFrom':str(DAY),'dateTo':str(DAY),'rrDate':str(DAY),'currency':'RUB','reportType':1,
            'nmId':123,'sellerOperName':'Продажа','docTypeName':'Продажа','quantity':1,'retailPriceWithDisc':'1000','forPay':'700','acquiringFee':'20',**values}


def source(raws, status='done', start=DAY, end=DAY):
    sku=seed([('wb','finance',str(r.get('nmId') or ''),DAY,'unclassified',None,None,r) for r in raws],start,end,wb_finance=True if status=='done' else 'queued')
    with Session(app.state.engine) as db:
        product=db.get(SKU,sku);product.cost=Decimal(100)
        account=db.scalar(select(Account).where(Account.tenant_id=='demo',Account.provider=='wb'))
        job=db.scalar(select(Job).where(Job.tenant_id=='demo',Job.account_id==account.id,Job.kind=='finance'))
        if status!='done':job.status=status
        account_id,job_id=account.id,job.id
        db.commit()
    return sku,account_id,job_id


def request(client,path='/v2/finance/wb',**params):
    login(client)
    return client.get(path,params={'since':str(DAY),'until':str(DAY),**params})


def settlement():
    rows=[row(),row(2),row(3,docTypeName='Возврат',sellerOperName='Возврат')]
    def service(identity,operation,**fields):return row(identity,sellerOperName=operation,docTypeName='',quantity=0,retailPriceWithDisc='0',forPay='0',acquiringFee='0',**fields)
    rows += [service(4,'Доставка',deliveryService='80'),service(5,'Возмещение издержек по перемещению и операционной обработке товара',rebillLogisticCost='999'),
             service(6,'Хранение',nmId=0,paidStorage='30'),service(7,'Обработка товара',paidAcceptance='20'),service(8,'Штраф',penalty='50'),
             service(9,'Удержание',deduction='100',bonusTypeName='WB Продвижение'),service(10,'Программа лояльности',cashbackAmount='20',cashbackCommissionChange='5'),
             row(11,sellerOperName='Компенсация скидки по программе лояльности',quantity=0,retailPriceWithDisc='0',forPay='15',acquiringFee='0',cashbackDiscount='15'),
             service(12,'Корректировка',additionalPayment='10')]
    return rows


def test_completed_report_reconciles_components_products_weeks_and_exports(client):
    source(settlement())
    response=request(client);assert response.status_code==200,response.text
    data=response.json();total=data['total']
    assert data['ready'] and Decimal(total['revenue'])==1000 and Decimal(total['payout'])==420
    assert Decimal(total['deductions'])==605 and Decimal(total['compensation'])==25
    assert Decimal(total['revenue'])-Decimal(total['deductions'])+Decimal(total['compensation'])==Decimal(total['payout'])
    assert total['components']['commission']=='-280.00' and total['components']['acquiring']=='-20.00'
    assert total['cogs']=='100.00' and total['profit']=='320.00' and total['sold']==2 and total['returned']==1
    assert sum(Decimal(r['payout']) for r in data['daily'])==sum(Decimal(r['payout']) for r in data['weeks'])==Decimal(total['payout'])
    assert Decimal(data['products'][0]['payout'])+Decimal(data['shared_payout'])==Decimal(total['payout'])
    assert len(data['reports'])==1 and data['reports'][0]['total']['payout']==total['payout']
    journal=request(client,'/v2/finance/wb/operations',limit=5).json()
    assert journal['total']==12 and len(journal['items'])==5 and journal['has_more']
    exported=request(client,'/v2/finance/wb/export',kind='operations')
    assert exported.status_code==200
    assert len(list(csv.reader(StringIO(exported.text.lstrip('\ufeff')),delimiter=';')))==13


@pytest.mark.parametrize('status',['queued','retry','running','failed'])
def test_unfinished_jobs_never_publish_amounts_charts_operations_or_csv(client,status):
    _,_,identity=source([row()],status=status)
    with Session(app.state.engine) as db:
        db.add(Page(tenant_id='demo',job_id=identity,number=1,request_cursor={},next_cursor={'rrdId':1},payload=[row()],payload_hash='1'*64));db.get(Job,identity).pages=1;db.commit()
    data=request(client).json()
    assert not data['ready'] and data['total'] is None and not data['reports']
    assert data['daily']==data['weeks']==data['products']==data['lines']==[]
    assert data['source']['loaded_rows']==1
    assert request(client,'/v2/finance/wb/operations').json()['items']==[]
    assert request(client,'/v2/finance/wb/export').status_code==409


def test_missing_day_keeps_period_hidden_but_a_complete_report_can_be_opened(client):
    _,account,identity=source([row()],start=DAY,end=DAY)
    r=request(client,since=str(DAY-timedelta(days=1))).json()
    assert not r['ready'] and r['total'] is None
    r=request(client,report=account+':101',since=str(DAY-timedelta(days=1))).json()
    assert r['ready'] and r['since']==r['until']==str(DAY)
    assert request(client,report='foreign:101').status_code==404


def test_default_selects_the_latest_contiguous_complete_days(client):
    source([row()],start=DAY-timedelta(days=6),end=DAY)
    login(client);data=client.get('/v2/finance/wb').json()
    assert data['ready'] and data['since']==str(DAY-timedelta(days=6)) and data['until']==str(DAY)


def test_tenant_and_provider_are_isolated_even_with_a_foreign_fact_using_own_account(client):
    _,account,identity=source([row()])
    with Session(app.state.engine) as db:
        db.add(Fact(tenant_id='other',account_id=account,kind='finance',source_id='foreign',external_sku='123',day=DAY,category='unclassified',raw=row(99,forPay='999999'),payload_hash='f'*64,job_id=identity))
        db.commit()
    data=request(client).json();assert data['total']['payout']=='700.00' and len(data['reports'])==1
    login(client,'buyer');assert client.get('/v2/finance/wb').status_code==403
    assert client.get('/v2/finance/wb/operations').status_code==403
    assert client.get('/v2/finance/wb/export').status_code==403


def test_currency_and_missing_cost_do_not_invent_profit_or_mix_rubles(client):
    sku,_,_=source([row(),row(2,reportId=202,currency='KZT',forPay='5000',retailPriceWithDisc='7000')])
    data=request(client).json();assert data['total']['revenue']=='1000.00' and data['currencies']==['KZT','RUB']
    foreign=request(client,currency='KZT').json();assert foreign['total']['revenue']=='7000.00' and foreign['total']['profit'] is None
    with Session(app.state.engine) as db:db.get(SKU,sku).cost=Decimal(0);db.commit()
    assert request(client).json()['total']['profit'] is None


@pytest.mark.parametrize('value',['NaN','Infinity','broken',True])
def test_invalid_amounts_block_the_report_instead_of_becoming_zero(client,value):
    source([row(forPay=value)])
    data=request(client).json();assert not data['ready'] and data['total'] is None and data['quality']
    assert request(client,'/v2/finance/wb/export').status_code==409


def test_filters_apply_before_pagination_and_csv_does_not_truncate_to_first_page(client):
    source([row(i) for i in range(1,64)]+[row(100,sellerOperName='Доставка',quantity=0,forPay='0',retailPriceWithDisc='0',acquiringFee='0',deliveryService='15')])
    page=request(client,'/v2/finance/wb/operations',q='Доставка',limit=1).json()
    assert page['total']==1 and page['items'][0]['operation']=='Доставка'
    category=request(client,'/v2/finance/wb/operations',category='logistics').json();assert category['total']==1
    exported=request(client,'/v2/finance/wb/export',kind='operations')
    assert len(list(csv.reader(StringIO(exported.text.lstrip('\ufeff')),delimiter=';')))==65


def test_csv_escapes_formula_text_and_preserves_negative_financial_numbers(client):
    sku,_,_=source([row(docTypeName='Возврат',sellerOperName='Возврат')])
    with Session(app.state.engine) as db:db.get(SKU,sku).name='=HYPERLINK("bad")';db.commit()
    r=request(client,'/v2/finance/wb/export',kind='products')
    values=list(csv.reader(StringIO(r.text.lstrip('\ufeff')),delimiter=';'))[1]
    assert values[1].startswith("'=HYPERLINK") and '-1000,00' in values and '-700,00' in values


def test_rebill_is_informative_and_adjustment_signs_are_preserved():
    ref=split(row(sellerOperName='Возмещение издержек по перемещению и операционной обработке товара',quantity=2,retailPriceWithDisc='0',forPay='0',acquiringFee='0',rebillLogisticCost='1000'))
    assert ref['payout']==0 and ref['transport_reference']==1000
    refund=split(row(docTypeName='Возврат',sellerOperName='Возврат',cashbackAmount='20',cashbackCommissionChange='5'))
    assert refund['payout']==Decimal(-675) and refund['components']['loyalty']==25
    returned_compensation=split(row(docTypeName='Возврат',sellerOperName='Добровольная компенсация при возврате',quantity=0,retailPriceWithDisc='0',forPay='100',acquiringFee='0'))
    assert returned_compensation['payout']==-100


def test_future_and_oversized_periods_are_rejected(client):
    source([row()])
    assert request(client,until=str(today()+timedelta(days=1))).status_code==422
    assert request(client,since=str(DAY-timedelta(days=366))).status_code==422
