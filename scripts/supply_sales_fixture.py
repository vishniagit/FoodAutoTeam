"""Build synthetic browser data only in a newly created /tmp preview folder."""
import argparse
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from apps.api.database import migrate
from apps.api.models import SKU, now
from apps.api.workspace_models import Supplier, Employee, Customer, Deal, PurchaseOrder, Receipt
from apps.api.supplier_sku_models import SKUProcurementParameter
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceOffer as Offer, MarketplaceJob as Job, MarketplaceFact as Fact
from apps.api.opex_models import CashPolicy, OpexEntry
from apps.api.local_account_models import LocalAccount
from apps.api.services.local_auth import hash_password
from apps.api.services.marketplace_reports import today


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database',type=Path)
    destination=parser.parse_args().database.resolve()
    if destination.exists() or destination.parent.parent!=Path('/tmp') or not destination.parent.name.startswith('supply-sales-preview-'):
        raise SystemExit('A new database in an owned /tmp/supply-sales-preview-* folder is required')
    engine=create_engine('sqlite:///'+str(destination));migrate(engine);day=today()
    with Session(engine) as db:
        db.add(CashPolicy(tenant_id='demo',ads_source='marketplace'))
        db.add(Employee(tenant_id='demo',name='Учебный владелец отчёта',subject='demo:head',roles=['head'],active=True))
        db.add(LocalAccount(id='preview-telegram-owner',tenant_id='demo',login='telegram-preview',roles=['head'],
            password_hash=hash_password('Synthetic-telegram-preview-2026'),active=True))
        db.add(Employee(tenant_id='demo',name='Учебный личный вход',subject='local:preview-telegram-owner',roles=['head'],active=True))
        for index,project in enumerate(('desktop','tablet','mobile-320','mobile-390')):
            sku=SKU(tenant_id='demo',code='PREVIEW-'+project,name='Синтетический товар '+project,category='Проверка',stock=8,cost=100,price=0,channels=['WB'],status='active')
            supplier=Supplier(tenant_id='demo',name='Поставщик '+project,country='RU',language='Русский',status='active',lead_days=14,moq=10,pack_size=10)
            db.add_all([sku,supplier]);db.flush()
            customer=Customer(tenant_id='demo',name='Клиент '+project,company='Учебная компания '+project)
            db.add(customer);db.flush()
            db.add(Deal(tenant_id='demo',customer_id=customer.id,title='Поставка '+project,amount=Decimal('300.50'),
                owner_role='marketplace_manager',expected_on=day+timedelta(days=7)))
            opening=PurchaseOrder(tenant_id='demo',supplier_id=supplier.id,sku_id=sku.id,quantity=8,unit_cost=Decimal('100'),
                expected_on=day-timedelta(days=1),status='received',note='Учебная начальная партия')
            db.add(opening);db.flush()
            db.add(Receipt(tenant_id='demo',order_id=opening.id,remaining=8,received=8,defective=0,
                expires_on=day+timedelta(days=60),lot='SYNTH-OPENING-'+project,note='Начальный запас для независимых браузерных сценариев'))
            db.add(OpexEntry(id='preview-cash-'+project,tenant_id='demo',day=day,period=day.replace(day=1),amount=Decimal('1000'),
                category='Прочие поступления',category_code='other_income',kind='other_income',direction='in',
                counterparty=customer.company,account='manual',created_by='synthetic',planned=False,review=False))
            db.add(SKUProcurementParameter(tenant_id='demo',sku_id=sku.id,supplier_id=supplier.id,unit_price=Decimal('12.35'),
                production_days=10,delivery_days=4,moq=10,pack_units=10,shelf_life_days=180,safety_days=7,source_ref='Учебная спецификация',effective_on=day))
            for n in (1,2):
                account=Account(tenant_id='demo',provider='wb',account_key=project+'-'+str(n),label=project+' · кабинет '+str(n),secret_ref='synthetic')
                db.add(account);db.flush()
                db.add(Offer(tenant_id='demo',account_id=account.id,external_sku='123',article=sku.code,name=sku.name,sku_id=sku.id,unit_factor=n,confirmed_by='synthetic'))
                for kind in ('sales','ads','finance'):
                    job=Job(tenant_id='demo',account_id=account.id,stream_id='synthetic-'+account.id+'-'+kind,kind=kind,
                        since=day-timedelta(days=29),until=day,status='done',next_attempt_at=now())
                    db.add(job);db.flush()
                    for offset,total,ad in ((12,'1000','1300.35'),(3,'1500','200.10')):
                        raw={'nmId':123,'docTypeName':'Продажа','sellerOperName':'Продажа','quantity':1,'retailPriceWithDisc':total,'forPay':str(Decimal(total)*Decimal('.7')),'deliveryService':'80'}
                        db.add(Fact(tenant_id='demo',account_id=account.id,kind=kind,source_id=kind+str(offset),external_sku='123',day=day-timedelta(days=offset),
                            category='42' if kind=='ads' else 'sale',amount=Decimal(ad) if kind=='ads' else Decimal(total) if kind=='sales' else None,
                            quantity=0 if kind=='ads' else 90 if kind=='sales' else 1,raw=raw if kind=='finance' else {},payload_hash='f'*64,job_id=job.id))
                db.add(Fact(tenant_id='demo',account_id=account.id,kind='stocks',source_id='stock',external_sku='123',day=day,
                    category='quantity',amount=None,quantity=5,raw={},payload_hash='b'*64,job_id='synthetic'))
                db.add(Fact(tenant_id='demo',account_id=account.id,kind='prices',source_id='price',external_sku='123',day=day,
                    category='price',amount=1000,quantity=None,raw={},payload_hash='c'*64,job_id='synthetic'))
        db.commit()
    engine.dispose()
    print('Synthetic supply/sales fixture created')


if __name__=='__main__':
    main()
