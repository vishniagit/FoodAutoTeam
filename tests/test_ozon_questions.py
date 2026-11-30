"""Question pagination, optional access, and reuse of the shared question screen."""
import asyncio
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_api import client, login
from test_marketplace_work import setup, capture, finish, DAY
from test_ozon_reviews import Source
from apps.api.main import app
from apps.api.marketplace_work_models import MarketplaceFact as Fact
from apps.api.connectors.http import AuthError, ResponseError
from apps.api.connectors.ozon_readonly import CapabilityError
from apps.api.connectors.ozon_questions import fetch, QUESTIONS


def question(identity='q',status='NEW'):
    return {'id':identity,'sku':456,'text':'Какой состав?','published_at':str(DAY)+'T10:00:00Z','status':status,
            'answers_count':4,'author_name':'Never persisted as a fact'}


def test_question_pages_and_empty_response():
    source=Source({'questions':[question()],'last_id':'next','has_next':True},{'questions':[],'has_next':False})
    first=asyncio.run(fetch(DAY,DAY,{},source));last=asyncio.run(fetch(DAY,DAY,first[1],source))
    assert not first[2] and last[2] and source.calls[1][1]['last_id']=='next'
    assert source.calls[0][0]==QUESTIONS and not QUESTIONS.write
    assert source.calls[0][1]['filter']['status']=='ALL'


@pytest.mark.parametrize('data',[
    {'questions':[question()],'last_id':'same','has_next':True},
    {'questions':[],'last_id':'next','has_next':True},
    {'questions':[question()],'has_next':True},
    {'questions':[],'has_next':'false'},
])
def test_question_cursor_validation(data):
    with pytest.raises(ResponseError):asyncio.run(fetch(DAY,DAY,{'last_id':'same'},Source(data)))


def test_question_access_failure_explains_subscription():
    with pytest.raises(CapabilityError,match='ozon_questions_unavailable') as error:
        asyncio.run(fetch(DAY,DAY,{},Source(AuthError('scope',403))))
    assert 'Premium Plus' in error.value.message
