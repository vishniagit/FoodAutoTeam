import base64
import json
from decimal import Decimal
import pytest
from sqlalchemy import func,select
from sqlalchemy.orm import Session
from test_api import client,login
from test_workspace_v2 import sources
from test_wb_finance_v2 import row,DAY
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact as Fact,MarketplacePage as Page,MarketplaceJob as Job
from apps.api.services.wb_finance_math import MONEY_FIELDS


def upload(account,raws=None,**overrides):
    raws=raws or [row()]
    raws=[{**{key:'0' for key in (*MONEY_FIELDS,'installmentCofinancingAmount','paymentSchedule')},**raw} for raw in raws]
    return {'manifest':{'account_id':account,'report_id':'101','since':str(DAY),'until':str(DAY),
        'currency':'RUB','report_type':1,'expected_rows':len(raws),'expected_payout':'700.00',
        'source_ref':'Synthetic cabinet export','full_report_confirmed':True,**overrides},
        'filename':'settlement.json','content':base64.b64encode(json.dumps(raws).encode()).decode()}


def test_full_report_preview_apply_retry_and_period_scope(client):
    account,*_=sources();login(client)
    body=upload(account)
    preview=client.post('/v2/finance/wb/import/preview',json=body)
    assert preview.status_code==200,preview.text
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Fact))==0
    body['preview_hash']=preview.json()['preview_hash']
    result=client.post('/v2/finance/wb/import',json=body)
    assert result.status_code==200,result.text
    assert result.json()['coverage_scope']=='report_only'
    assert client.post('/v2/finance/wb/import',json=body).json()['duplicate']
    with Session(app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(Fact))==1
        assert db.scalar(select(func.count()).select_from(Page))==1
        # Published older consumers select only done finance jobs; a manually
        # imported report must stay outside whole-account coverage on rollback.
        assert db.scalar(select(func.count()).select_from(Job).where(Job.kind=='finance',Job.status=='done'))==0
        assert db.scalar(select(func.count()).select_from(Job).where(Job.status=='imported'))==1
    selected=client.get('/v2/finance/wb',params={'report':account+':101'}).json()
    assert selected['ready'] and Decimal(selected['total']['payout'])==700
    assert selected['source']['origin']=='cabinet' and selected['source']['updated_at']
    downloaded=client.get('/v2/finance/wb/import/source/'+result.json()['job_id'])
    assert downloaded.status_code==200 and downloaded.content==base64.b64decode(body['content'])
    assert 'no-store' in downloaded.headers['cache-control']
    login(client,'buyer')
    assert client.get('/v2/finance/wb/import/source/'+result.json()['job_id']).status_code==403
    login(client)
    period=client.get('/v2/finance/wb',params={'since':str(DAY),'until':str(DAY)}).json()
    assert not period['ready'] and period['total'] is None
    # A report may be complete while the whole seller period still lacks others.
    assert period['reports'] and period['reports'][0]['id']=='101'


@pytest.mark.parametrize('changes',[{'expected_rows':2},{'expected_payout':'699.99'},
    {'full_report_confirmed':False},{'currency':'USD'},{'report_id':'202'},{'account_id':'foreign'}])
def test_bad_manifest_does_not_publish_any_rows(client,changes):
    account,*_=sources();login(client)
    response=client.post('/v2/finance/wb/import/preview',json=upload(account,**changes))
    assert response.status_code in (404,422)
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Fact))==0


@pytest.mark.parametrize('raws',[[row(),row()],[row(paymentSchedule='2')],[row(forPay='NaN')],[row(rrdId=None)]])
def test_duplicate_and_unverified_operations_are_rejected(client,raws):
    account,*_=sources();login(client)
    assert client.post('/v2/finance/wb/import/preview',json=upload(account,raws)).status_code==422


def test_import_requires_write_role_and_exact_preview(client):
    account,*_=sources();login(client,'buyer')
    body=upload(account)
    assert client.post('/v2/finance/wb/import/preview',json=body).status_code==403
    login(client);body['preview_hash']='0'*64
    assert client.post('/v2/finance/wb/import',json=body).status_code==409
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Fact))==0
