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


@pytest.mark.parametrize('changes',[{'expected_rows':2},{'expected_payout':'699.99'},
    {'full_report_confirmed':False},{'currency':'USD'},{'report_id':'202'},{'account_id':'foreign'}])
def test_bad_manifest_does_not_publish_any_rows(client,changes):
    account,*_=sources();login(client)
    response=client.post('/v3/finance/advanced/wb/import/preview',json=upload(account,**changes))
    assert response.status_code in (404,422)
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Fact))==0


@pytest.mark.parametrize('raws',[[row(),row()],[row(paymentSchedule='2')],[row(forPay='NaN')],[row(rrdId=None)]])
def test_duplicate_and_unverified_operations_are_rejected(client,raws):
    account,*_=sources();login(client)
    assert client.post('/v3/finance/advanced/wb/import/preview',json=upload(account,raws)).status_code==422


def test_import_requires_write_role_and_exact_preview(client):
    account,*_=sources();login(client,'buyer')
    body=upload(account)
    assert client.post('/v3/finance/advanced/wb/import/preview',json=body).status_code==403
    login(client);body['preview_hash']='0'*64
    assert client.post('/v3/finance/advanced/wb/import',json=body).status_code==409
    with Session(app.state.engine) as db: assert db.scalar(select(func.count()).select_from(Fact))==0
