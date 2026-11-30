"""A partial Ozon metric vector must never become a fabricated funnel."""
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
from apps.api.connectors import ozon_analytics as connector


def row(sku='456',day='2026-10-09',values=None):
    return {'dimensions':[{'id':sku,'name':'Ozon product'},{'id':day,'name':''}],
            'metrics':values or [100,20,5,1000],'_metrics':list(connector.METRICS)}


def test_analytics_pages_empty_and_pacing_contract(monkeypatch):
    monkeypatch.setattr(connector,'PAGE',1)
    source=Source({'result':{'data':[row()],'totals':[100,20,5,1000]}},{'result':{'data':[],'totals':[0,0,0,0]}})
    first=asyncio.run(connector.fetch(DAY,DAY,{},source));last=asyncio.run(connector.fetch(DAY,DAY,first[1],source))
    assert not first[2] and last[2] and source.calls[1][1]['offset']==1
    assert not source.calls[0][0].write
    assert source.calls[0][1]['date_from']=='2026-09-26' and source.calls[0][1]['date_to']=='2026-10-09'
    assert source.calls[0][1]['metrics']==list(connector.METRICS)
    from apps.api.connectors.marketplace_work import request_interval
    assert request_interval('ozon','funnel')>=61


def test_analytics_repeated_page_is_an_error(monkeypatch):
    monkeypatch.setattr(connector,'PAGE',1)
    page={'result':{'data':[row()],'totals':[100,20,5,1000]}}
    source=Source(page,page);first=asyncio.run(connector.fetch(DAY,DAY,{},source))
    with pytest.raises(ResponseError,match='pagination_cursor_did_not_advance'):
        asyncio.run(connector.fetch(DAY,DAY,first[1],source))


@pytest.mark.parametrize('data',[
    {'result':{'data':[row(values=[27,35100])],'totals':[27,35100]}},
    {'result':{'data':[],'totals':[0,0]}},
])
def test_partial_metric_vectors_require_access_instead_of_mapping_positions(data):
    with pytest.raises(CapabilityError,match='ozon_funnel_unavailable'):
        asyncio.run(connector.fetch(DAY,DAY,{},Source(data)))


def test_analytics_forbidden_is_explained():
    with pytest.raises(CapabilityError):asyncio.run(connector.fetch(DAY,DAY,{},Source(AuthError('scope',403))))
