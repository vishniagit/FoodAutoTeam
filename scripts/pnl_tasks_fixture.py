"""Synthetic cash and plan evidence for an owned P&L browser rehearsal."""
from hashlib import sha256
from pathlib import Path
import sys
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from apps.api.database import migrate
from apps.api.main import seed
from apps.api.local_account_models import LocalAccount
from apps.api.workspace_models import Employee
from apps.api.opex_models import CashPayrollGrant,OpexEntry
from apps.api.calculation_models import CalculationImport,CalculationSourceRow
from apps.api.domains.cash_ledger import Operation
from apps.api.services import cash_ledger,cash_audit
from apps.api.services.local_auth import hash_password
from datetime import date
from uuid import uuid4


def main():
    path=Path(sys.argv[1]).resolve()
    if path.exists() or not path.is_relative_to(ROOT/'artifacts/pnl-c1-c6-20261108/runtime'):raise SystemExit('Owned new fixture path required')
    engine=create_engine('sqlite:///'+str(path));migrate(engine)
    user={'id':'local:pnl-browser','tenant_id':'pnl-browser','roles':['admin'],'demo':False}
    with Session(engine) as db:
        seed(db)
        db.add(LocalAccount(id='pnl-browser',tenant_id=user['tenant_id'],login='pnl-browser',roles=['admin'],password_hash=hash_password('Synthetic-pnl-browser-20261109'),active=True))
        db.add(Employee(tenant_id=user['tenant_id'],subject=user['id'],name='Учебный финансист',roles=['admin'],active=True))
        db.add(CashPayrollGrant(tenant_id=user['tenant_id'],subject_hash=sha256(user['id'].encode()).hexdigest(),source_ref='synthetic fixture'))
        cash_ledger.seed(db,user['tenant_id'])
        cash_ledger.write(db,user,Operation(id=uuid4(),paid_on=date(2026,10,3),period=date(2026,10,1),amount='1000000.00',account='manual',direction='in',kind='financing',category_code='financing',counterparty='Учебное финансирование'),
            source_entry={'source_key':'a'*64,'source':{'document':'pnl-synthetic','sheet':'затраты факт'}})
        unresolved=OpexEntry(tenant_id=user['tenant_id'],day=date(2026,10,5),period=date(2026,10,1),amount='100000.00',account='manual',direction='out',kind='unclassified',category_code='',category='спец вб',counterparty='Учебная статья',note='',created_by=user['id'],review=True,source_key='b'*64,source={'document':'pnl-synthetic','sheet':'затраты факт'})
        db.add(unresolved);cash_audit.save_revision(db,user,unresolved)
        document=CalculationImport(id='pnl-synthetic',tenant_id=user['tenant_id'],name='Учебный план затрат',source_ref='synthetic',fingerprint='c'*64,metadata_snapshot={},created_by=user['id']);db.add(document)
        rows=[(1,{'A':'Затраты','T':'ПРОГНОЗ','U':'ПРОГНОЗ','V':'ПРОГНОЗ','AA':'ПРОГНОЗ','AB':'ПРОГНОЗ','AC':'ПРОГНОЗ'}),
            (2,{'A':'Затраты','M':'январь 2026','T':'август 2026','U':'август 2028','V':'август 2033','AA':'сентябрь 2026','AB':'октябрь 2026','AC':'ноябрь 2027'}),
            (64,{'A':'ОБЩИЕ ПРОДАЖИ факт/прогноз','T':'14925233','U':'20407796','V':'20407796','AA':'12541390','AB':'12200000','AC':'15400000'})]
        for position,(line,raw) in enumerate(rows):db.add(CalculationSourceRow(tenant_id=user['tenant_id'],import_id=document.id,position=position,kind='budget',sheet='план затрат',source_line=line,payload={'raw':raw,'formulas':{}},issues=[],status='review'))
        db.commit()
    engine.dispose();print('Synthetic P&L fixture ready; no external delivery')


if __name__=='__main__':main()
