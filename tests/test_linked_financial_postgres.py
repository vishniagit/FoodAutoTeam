"""Real transaction races run only in the disposable PostgreSQL fixture."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from fastapi import HTTPException
from test_postgres import postgres
from apps.api.opex_models import CashImport, CashPayrollGrant, CashRule, OpexEntry
from apps.api.services import cash_ledger as cash, cash_rules

USER={'tenant_id':'source-native','id':'source-native-owner','roles':['finance'],'demo':False}


def test_concurrent_statement_acceptance_rematches_and_posts_once(postgres):
    empty={'issues':[],'balances':[],'accounts':[],'reports':[]}
    ids=[]
    with Session(postgres) as db:
        for index in range(2):
            operation={'paid_on':'2026-10-15','period':'2026-10-01','amount':'100.01','account':'manual','direction':'out',
                'kind':'opex','category_code':'rent','category':'Аренда','counterparty':'Synthetic company','note':'Invoice one',
                'planned':False,'review':False,'source_key':str(index)*64,'issues':[],
                'source':{'document':'source-'+str(index),'sheet':'fact','line':index+3,'label':'Аренда'}}
            row=cash.save_preview(db,USER,'Synthetic statement',{**empty,'operations':[operation]});ids.append(row.id)
        db.commit()
    def accept(identity):
        with Session(postgres) as db:
            result=cash.apply_import(db,USER,db.get(CashImport,identity),1);db.commit();return result['created']
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(accept,ids))
    assert sorted(results)==[0,1]
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry).where(OpexEntry.tenant_id==USER['tenant_id']))==1


def test_concurrent_rule_acceptance_has_one_winner_and_keeps_evidence(postgres):
    with Session(postgres) as db:
        db.add(CashPayrollGrant(tenant_id=USER['tenant_id'],subject_hash=sha256(USER['id'].encode()).hexdigest(),source_ref='Synthetic native authorization'))
        db.add(OpexEntry(tenant_id=USER['tenant_id'],day=date(2026,10,15),period=date(2026,10,1),amount=100,
            account='manual',direction='out',kind='unclassified',category_code='',category='Native article',
            created_by='synthetic',source_key='r'*64,source={'label':'Native article'}))
        db.commit()
        preview=cash_rules.preview(db,USER,'Native article','out','services','opex',version=0)
    def accept(_):
        with Session(postgres) as db:
            try:
                result=cash_rules.save(db,USER,'Native article','out','services','opex',version=0,preview_hash=preview['preview_hash'])
                db.commit();return result['version']
            except HTTPException as error:db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(accept,range(2)))
    assert sorted(results)==[1,409]
    with Session(postgres) as db:
        assert db.scalar(select(func.count()).select_from(CashRule).where(CashRule.tenant_id==USER['tenant_id']))==1
        row=db.scalar(select(OpexEntry).where(OpexEntry.tenant_id==USER['tenant_id']))
        assert row.category_code=='services' and row.source['label']=='Native article'
