"""Read-only Ozon reviews, with synthetic responses and tenant-scoped storage."""
import asyncio
from unittest.mock import patch
import pytest
from sqlalchemy import select, update
from sqlalchemy.orm import Session
from test_api import client, login
from test_marketplace_work import setup, capture, finish, due, DAY
from apps.api.main import app
from apps.api.models import now
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceStream as Stream, MarketplaceJob as Job, MarketplaceFact as Fact
from apps.api.workspace_models import Review
from apps.api.connectors.http import AuthError, ResponseError
from apps.api.connectors.ozon_readonly import CapabilityError
from apps.api.connectors.ozon_reviews import REVIEWS, fetch
from apps.api.services import marketplace_work as work


def review(identity='same', status='NEW'):
    return {'id':identity,'sku':456,'rating':2,'text':'Повреждена упаковка','published_at':str(DAY)+'T10:00:00Z',
            'status':status,'comments_amount':3,'author_name':'Never stored in facts'}


class Source:
    def __init__(self,*responses):self.responses=iter(responses);self.calls=[]
    async def request(self,method,payload):
        self.calls.append((method,payload));result=next(self.responses)
        if isinstance(result,Exception):raise result
        return result


def test_review_contract_and_pages_are_read_only():
    source=Source({'reviews':[review()],'last_id':'next','has_next':True},{'reviews':[],'last_id':'','has_next':False})
    first=asyncio.run(fetch(DAY,DAY,{},source));last=asyncio.run(fetch(DAY,DAY,first[1],source))
    assert first[0]==[review()] and not first[2] and last[2]
    assert source.calls[0][0]==REVIEWS and not REVIEWS.write
    assert REVIEWS.path=='/v2/review/list'
    assert source.calls[0][1]['filters']['status']=='ALL' and source.calls[1][1]['last_id']=='next'
    assert source.calls[0][1]['limit']==100


@pytest.mark.parametrize('data',[
    {'reviews':[],'last_id':'next','has_next':True},
    {'reviews':[review()],'last_id':'same','has_next':True},
    {'reviews':[review()],'has_next':True},
    {'reviews':[review()],'has_next':'false'},
])
def test_review_cursor_does_not_certify_invalid_or_repeated_pages(data):
    with pytest.raises(ResponseError):asyncio.run(fetch(DAY,DAY,{'last_id':'same'},Source(data)))


@pytest.mark.parametrize('status',[401,403])
def test_review_access_is_explained_without_source_message_or_secret(status):
    with pytest.raises(CapabilityError) as error:
        asyncio.run(fetch(DAY,DAY,{},Source(AuthError('authentication_or_scope_failed',status))))
    assert error.value.message.startswith('Ozon не подключён:')
    assert ('Ключ отклонён' if status==401 else 'Управление отзывами') in error.value.message
