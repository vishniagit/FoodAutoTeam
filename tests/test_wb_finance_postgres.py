"""Real PostgreSQL JSON grouping and incomplete-page gates in isolated schemas."""
from datetime import datetime,timezone
from sqlalchemy.orm import Session
from test_sales_signals_postgres import pg_signals
from test_wb_finance_v2 import row,DAY
from apps.api.marketplace_work_models import MarketplaceAccount as Account,MarketplaceJob as Job,MarketplaceFact as Fact,MarketplacePage as Page
from apps.api.services.wb_finance_v2 import overview


def prepare(db,status):
    db.add(Account(id='wb-one',tenant_id='one',provider='wb',account_key='synthetic',label='Synthetic WB',secret_ref='not-a-secret'))
    db.add(Job(id='wb-job',tenant_id='one',account_id='wb-one',stream_id='synthetic',kind='finance',since=DAY,until=DAY,status=status,next_attempt_at=datetime.now(timezone.utc),pages=1))
    db.add(Fact(tenant_id='one',account_id='wb-one',job_id='wb-job',kind='finance',source_id='1',external_sku='123',day=DAY,category='unclassified',raw=row(),payload_hash='f'*64))
    db.add(Page(tenant_id='one',job_id='wb-job',number=1,request_cursor={},next_cursor={},payload=[row()],payload_hash='f'*64))
    db.commit()


def test_completed_json_headers_group_and_amounts_reconcile_on_postgres(pg_signals):
    with Session(pg_signals) as db:
        prepare(db,'done')
        result=overview(db,{'tenant_id':'one'},since=DAY,until=DAY)
        assert result['ready'] and result['total']['payout']=='700.00'
        assert result['reports'][0]['id']=='101' and result['reports'][0]['rows']==1
        assert result['source']['loaded_rows']==1


def test_saved_postgres_pages_never_bypass_the_completed_job_gate(pg_signals):
    with Session(pg_signals) as db:
        prepare(db,'retry')
        result=overview(db,{'tenant_id':'one'},since=DAY,until=DAY)
        assert not result['ready'] and result['total'] is None and result['products']==[]
        assert result['source']['loaded_rows']==1 and result['reports']==[]
