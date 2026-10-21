"""The complete Ozon calendar uses the existing promo screen and safe counts."""
import asyncio
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client
from test_marketplace_work import setup, capture, finish, DAY
from test_ozon_reviews import Source
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact as Fact
from apps.api.connectors.http import AuthError, ResponseError
from apps.api.connectors.ozon_readonly import CapabilityError
from apps.api.connectors.ozon_promos import PROMOS, fetch


def promo():
    return {'id':7,'title':'Ozon promo','date_start':'2026-10-01T00:00:00Z','date_end':'2099-01-01T00:00:00Z',
            'participating_products_count':4,'potential_products_count':10,'banned_products_count':0}


def test_calendar_is_one_complete_read_without_pagination():
    source=Source({'result':[promo()]})
    rows,checkpoint,done=asyncio.run(fetch(DAY,DAY,{},source))
    assert rows==[promo()] and done and checkpoint=={'complete':True}
    assert source.calls==[(PROMOS,{})] and not PROMOS.write and PROMOS.verb=='GET'
    assert asyncio.run(fetch(DAY,DAY,{},Source({'result':[]})))[2]
    with pytest.raises(ResponseError,match='invalid_promos_checkpoint'):
        asyncio.run(fetch(DAY,DAY,checkpoint,source))


def test_calendar_access_failure_does_not_pretend_a_subscription_is_required():
    with pytest.raises(CapabilityError) as error:
        asyncio.run(fetch(DAY,DAY,{},Source(AuthError('scope',403))))
    assert 'чтени' in error.value.message and 'Premium' not in error.value.message


def test_calendar_rejects_invalid_schema():
    with pytest.raises(ResponseError):asyncio.run(fetch(DAY,DAY,{},Source({'result':{}})))


def test_promos_repeat_without_duplicates_and_preserve_tenant_stock_unknown(client,monkeypatch):
    accounts=setup(client,monkeypatch)
    with Session(app.state.engine) as db:
        db.add(Fact(tenant_id='other',account_id=accounts['ozon']['id'],kind='promos',source_id='7',external_sku='',day=DAY,
                    category='promo',raw={'name':'Foreign'},payload_hash='0'*64,job_id='foreign'));db.commit()
    finish(capture(client,accounts['ozon'],'promos'),[promo(),promo()])
    finish(capture(client,accounts['ozon'],'promos'),[promo()])
    with Session(app.state.engine) as db:
        assert len(list(db.scalars(select(Fact).where(Fact.tenant_id=='demo',Fact.kind=='promos'))))==1
        assert db.scalar(select(Fact).where(Fact.tenant_id=='other',Fact.kind=='promos')) is not None
    data=client.get('/v2/sales/promos').json();item=next(row for row in data['items'] if row['channel']=='Ozon')
    assert item['in_total']==4 and item['out_total']==10 and item['out_label']=='Доступно для акции'
    assert item['in_stock'] is None and item['out_stock'] is None and item['participation'] is None
    assert all(row['name']!='Foreign' for row in data['items'])
