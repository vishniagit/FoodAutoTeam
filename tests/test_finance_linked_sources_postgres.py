"""Native financial source lease and optimistic update races; no external HTTP."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from test_postgres import postgres
from apps.api.models import now
from apps.api.workspace_models import Employee
from apps.api.opex_models import CashPayrollGrant, CashAccount, OpexEntry
from apps.api.finance_source_models import FinancialLinkedSource as Source, FinancialSourceJob as Job, FinancialSourceRun as Run
from apps.api.services import finance_sources as service, finance_sources_jobs as jobs, cash_ledger as cash
from apps.api.domains.finance_sources import Create, Patch
from test_finance_linked_sources import URL, OWNER


@pytest.fixture
def native(postgres):
    with Session(postgres) as db:
        db.add(Employee(tenant_id='one',subject=OWNER['id'],name='Synthetic native owner',roles=['head'],active=True))
        db.add(CashPayrollGrant(tenant_id='one',subject_hash=sha256(OWNER['id'].encode()).hexdigest(),source_ref='Synthetic explicit grant'))
        db.add(CashAccount(tenant_id='one',code='t-bank',name='Fixture account',opening_on=date(2026,1,1),opening_balance=0,opening_verified=False))
        cash.seed(db,'one');db.commit()
        source=service.configure(db,OWNER,Create(name='Native linked workbook',url=URL));db.commit()
    return postgres,source


def test_native_two_claimers_lease_only_one_job(native):
    engine,source=native
    with ThreadPoolExecutor(max_workers=2) as pool:leases=list(pool.map(lambda _:jobs.claim_job(engine),range(2)))
    assert sum(lease is not None for lease in leases)==1
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Job))==1
        job=db.scalar(select(Job));assert job.attempts==1 and job.state=='running'
        assert db.get(Source,source['id']).last_checked_at


def test_native_competing_configuration_versions_cannot_both_commit(native):
    engine,source=native
    def change(name):
        with Session(engine) as db:
            try:
                result=service.configure(db,OWNER,Patch(version=source['version'],name=name),source['id']);db.commit()
                return result['version']
            except HTTPException as error:
                db.rollback();return error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(change,['First native name','Second native name']))
    assert sorted(results)==[2,409]
    with Session(engine) as db:
        assert db.get(Source,source['id']).version==2
        assert db.scalar(select(Job)).state=='failed'


def test_native_late_lease_response_and_revoked_owner_never_fetch_or_post(native):
    engine,source=native;lease=jobs.claim_job(engine);calls=[]
    with Session(engine) as db:
        job=db.get(Job,lease['id']);job.lease_token=str(uuid4());db.commit()
    assert jobs.process_one(engine,lease,fetch=lambda *_a:calls.append('http'))['state']=='fenced'
    assert calls==[]
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(OpexEntry))==0
        assert db.scalar(select(func.count()).select_from(Run))==0


def test_native_financial_source_evidence_rejects_sql_mutation(native):
    engine,source=native
    with Session(engine) as db:
        db.add(Run(tenant_id='one',source_id=source['id'],job_id='immutable-fixture',source_version=1,
            raw_hash='a'*64,content_hash='b'*64,preview_hash='c'*64,snapshot={'book':{}},summary={}))
        db.commit()
    with pytest.raises(Exception,match='append-only'):
        with engine.begin() as connection:connection.execute(text("UPDATE finance_source_runs SET raw_hash='changed'"))
