"""Body limits before parser invocation, independent of declared/chunked size."""
import asyncio
from types import SimpleNamespace
import pytest
from apps.api.main import app
from apps.api.services.request_body_limit import RequestBodyLimitMiddleware,body_limit_from_env,DEFAULT_LIMIT
from test_api import client,login


def run_body(chunks,headers=(),limit=1024):
    invoked=[];sent=[];reads=[]
    messages=list(chunks)
    async def receive():
        reads.append(True)
        return messages.pop(0) if messages else {'type':'http.disconnect'}
    async def send(message):sent.append(message)
    async def downstream(scope,receive,send):invoked.append(await receive())
    scope={'type':'http','headers':headers,'app':SimpleNamespace(state=SimpleNamespace(request_body_limit=limit))}
    asyncio.run(RequestBodyLimitMiddleware(downstream)(scope,receive,send))
    return invoked,sent,reads


def test_oversized_header_rejected_without_reading_or_parsing():
    called,sent,reads=run_body([],[(b'content-length',b'1025')])
    assert not called and not reads and sent[0]['status']==413
    assert (b'cache-control',b'no-store') in sent[0]['headers']


def test_chunked_overflow_rejected_before_parser():
    called,sent,_=run_body([{'type':'http.request','body':b'x'*600,'more_body':True},
                          {'type':'http.request','body':b'y'*425}])
    assert not called and sent[0]['status']==413


def test_boundary_replayed_exactly_once_without_byte_loss():
    called,sent,_=run_body([{'type':'http.request','body':b'a'*500,'more_body':True},
                          {'type':'http.request','body':b'b'*524}],[(b'content-length',b'1024')])
    assert called==[{'type':'http.request','body':b'a'*500+b'b'*524,'more_body':False}]
    assert not sent


@pytest.mark.parametrize('headers',[
    [(b'content-length',b'-1')],[(b'content-length',b'not-an-integer')],
    [(b'content-length',b'2'),(b'content-length',b'3')],[(b'content-length',b'99999999999999999')]])
def test_invalid_length_rejected_without_parsing(headers):
    called,sent,reads=run_body([],headers)
    assert not called and not reads and sent[0]['status']==400


def test_length_mismatch_is_not_passed_to_parser():
    called,sent,_=run_body([{'type':'http.request','body':b'abc'}],[(b'content-length',b'4')])
    assert not called and sent[0]['status']==400


def test_disconnect_never_invokes_business_application():
    called,sent,_=run_body([{'type':'http.request','body':b'abc','more_body':True},{'type':'http.disconnect'}])
    assert not called and sent[0]['status'] == 499 and not sent[1]['body']


def test_default_preserves_existing_encoded_png_upload_contract():
    data=b'x'*11200000
    called,sent,_=run_body([{'type':'http.request','body':data}],limit=DEFAULT_LIMIT)
    assert called[0]['body']==data and not sent


def test_invalid_configuration_and_state_fail_closed():
    for value in ['false','0','33554433','1000000000000000000000']:
        with pytest.raises(ValueError):body_limit_from_env({'API_MAX_REQUEST_BYTES':value})
    called,sent,_=run_body([],limit=False)
    assert not called and sent[0]['status']==503


def test_real_body_overflow_does_not_create_task(client):
    login(client)
    before=client.get('/v3/tasks').json()
    app.state.request_body_limit=1024
    response=client.post('/v3/tasks',content=b'{' + b' '*1100 + b'}',headers={'Content-Type':'application/json'})
    assert response.status_code==413 and response.headers['cache-control']=='no-store'
    assert client.get('/v3/tasks').json()==before
