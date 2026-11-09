"""Fresh synthetic finance workspace; never opens a working database."""
import argparse
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from apps.api.main import seed
from apps.api.database import migrate
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.opex_models import CashAccount,OpexEntry
from apps.api.services.local_auth import hash_password
from apps.api.services import pnl
from apps.api.pnl_schemas import PnlSave


def main():
    parser=argparse.ArgumentParser();parser.add_argument('database',type=Path);target=parser.parse_args().database.resolve()
    if target.exists() or not target.is_relative_to(ROOT/'artifacts/finance-management/runtime'):
        raise SystemExit('A fresh owned finance-management fixture path is required')
    engine=create_engine('sqlite:///'+str(target));migrate(engine)
    with Session(engine) as db:
        seed(db);password=hash_password('Synthetic-finance-management-2026')
        for project in ('desktop','mobile-320','mobile-390'):
            for area in ('pnl','requests','calendar'):
                identity='finance-'+project+'-'+area;tenant=identity
                db.add(LocalAccount(id=identity,tenant_id=tenant,login=identity,roles=['head'],password_hash=password,active=True))
                db.add(Employee(tenant_id=tenant,subject='local:'+identity,name='Учебный руководитель',roles=['head'],active=True))
                db.add(CashAccount(tenant_id=tenant,code='manual',name='Расчётный счёт',opening_on=date(2026,9,1),opening_balance=Decimal('20000'),opening_verified=True))
                if area=='pnl':
                    user={'id':'local:'+identity,'tenant_id':tenant,'roles':['head']}
                    data=pnl.report(db,user,'2026-10')
                    amounts={code:'0.00' for code in pnl.LABELS};amounts.update(sales='100000.00',cogs='40000.00',company_opex='10000.00')
                    pnl.save(db,user,'2026-10',PnlSave(version=0,source_hash=data['source_hash'],
                        settings={**data['settings'],'tax_regime':'Учебный подтверждённый режим','vat_status':'not_payer',
                            'business_expenses_confirmed':True,'delivery_treatment':'journal_opex','self_buyouts':'as_source'},
                        lines=[{'code':code,'mode':'replace','amount':amount,'verified':True,'source_note':'Учебное подтверждение за октябрь'} for code,amount in amounts.items()]))
                if area=='requests':
                    for amount,day in (('5000',date(2026,9,15)),('7000',date(2026,11,2))):
                        db.add(OpexEntry(tenant_id=tenant,day=day,period=day.replace(day=1),amount=Decimal(amount),account='manual',
                            kind='opex',direction='out',category_code='services',category='Услуги',counterparty='Учебный сервис',created_by='fixture'))
                if area=='calendar':
                    for amount,day,direction,category,kind in [('5000',date(2026,11,6),'in','income','marketplace_income'),('2000',date(2026,11,10),'out','services','opex')]:
                        db.add(OpexEntry(tenant_id=tenant,day=day,period=day.replace(day=1),amount=Decimal(amount),account='manual',
                            kind=kind,direction=direction,category_code=category,category='Плановая операция',counterparty='Учебная компания',created_by='fixture',planned=True))
        db.commit()
    engine.dispose();print('Synthetic finance fixture ready; no worker or external delivery')


if __name__=='__main__':main()
