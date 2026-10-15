"""WB sold from the seller's own warehouse: not out of stock, and days of stock count only WB warehouse sales."""
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client,login
from test_stock_signals_v2 import seed
from apps.api.services.marketplace_reports import today as moscow_today
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact as Fact,MarketplaceJob as Job,MarketplaceAccount as Account

OWN={'warehouseType':'Склад продавца'}
WB={'warehouseType':'Склад WB'}


def wb_stock(quantity):
    with Session(app.state.engine) as db:
        a=db.scalar(select(Account.id).where(Account.provider=='wb'));job=db.scalar(select(Job).where(Job.account_id==a)).id
        db.add(Fact(tenant_id='demo',account_id=a,kind='stocks',source_id='wb-total',external_sku='123',day=moscow_today(),category='quantity',amount=None,quantity=quantity,
                    warehouse='Склады WB',raw={'nmId':123,'chrtId':'all','warehouseId':'wb','warehouseName':'Склады WB','quantity':quantity},payload_hash='0'*64,job_id=job))
        db.commit()


def test_wb_sold_from_own_warehouse_is_not_out_of_stock(client):
    sku=seed([],[('wb',d,1,OWN) for d in range(1,29)]);wb_stock(0)
    login(client);item=next(p for p in client.get('/v2/supply/stock').json()['products'] if p['id']==sku and p['provider']=='wb')
    assert item['status']=='own' and Decimal(item['daily_own'])==1 and item['own_week']==7 and item['days'] is None
    assert client.get('/v2/sales/signals').json()['stockouts']==[]


def test_wb_days_of_stock_count_only_wb_warehouse_sales(client):
    sku=seed([],[('wb',d,1,OWN) for d in range(1,29)]+[('wb',d,1,WB) for d in range(1,29)]);wb_stock(40)
    login(client);item=next(p for p in client.get('/v2/supply/stock').json()['products'] if p['id']==sku and p['provider']=='wb')
    assert Decimal(item['daily'])==2 and Decimal(item['daily_own'])==1 and item['days']=='40' and item['status']=='ok'
