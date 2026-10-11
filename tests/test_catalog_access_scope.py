"""Actual cookie actor→fresh policy→core catalog SQL, isolated temp app database."""
from uuid import uuid4
import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session
from apps.api.models import SKU
from test_api import client,login
from test_access_policy_central import configure


def seed(client):
    with Session(client.app.state.engine) as db:
        for identity,tenant,brand,category in (
            ('scope-a1','demo','Scope Alpha','Scope Food'),('scope-a2','demo','Scope Alpha','Scope Food'),
            ('scope-b','demo','Scope Beta','Scope Food'),('scope-category','demo','Scope Alpha','Other category'),
            ('scope-empty','demo','',''),('scope-white','demo','\u00a0\u2003','\t'),
            ('scope-case','demo','scope alpha','Scope Food'),('scope-foreign','foreign','Scope Alpha','Scope Food')):
            db.add(SKU(id=identity,tenant_id=tenant,code=identity,name='Scoped synthetic product '+identity,category=category,brand=brand,price=123,cost=77,stock=11,version=1))
        db.commit()
def scope():return {'brands':{'mode':'allowlist','values':['Scope Alpha']},'categories':{'mode':'allowlist','values':['Scope Food']}}
def statements(client):
    captured=[]
    def observe(conn,cursor,sql,params,context,many):captured.append(sql.lower())
    event.listen(client.app.state.engine,'before_cursor_execute',observe)
    return captured,observe


def test_mounted_catalog_and_options_exact_and_scope_tenant_before_limit(client):
    seed(client);login(client,'viewer');configure(client,'demo:viewer',**scope())
    result=client.get('/catalog-page',params={'limit':1});assert result.status_code==200,result.text
    first=result.json();assert len(first['items'])==1 and first['has_more']
    second=client.get('/catalog-page',params={'limit':1,'cursor':first['next_cursor']}).json()
    assert {first['items'][0]['id'],second['items'][0]['id']}=={'scope-a1','scope-a2'}
    assert not second['has_more'] and second['next_cursor'] is None
    assert {row['id'] for row in client.get('/catalog').json()}=={'scope-a1','scope-a2'}
    assert client.get('/catalog-options/scope-a1').json()=={'id':'scope-a1','code':'scope-a1','name':'Scoped synthetic product scope-a1','version':1,'status':'draft'}
    for identity in ('scope-b','scope-category','scope-foreign','scope-case','missing'):
        assert client.get('/catalog-options/'+identity).status_code==404
    assert client.get('/catalog-page',params={'q':'scope-b'}).json()['items']==[]
    assert client.get('/catalog-page',params={'category':'Other category'}).json()['items']==[]


def test_empty_deny_all_and_explicit_unknown_are_not_imputed(client):
    seed(client);login(client,'viewer');configure(client,'demo:viewer',brands={'mode':'allowlist','values':[]})
    empty=client.get('/catalog-page').json();assert empty['items']==[] and not empty['has_more'] and empty['next_cursor'] is None
    assert client.get('/catalog').json()==[] and client.get('/catalog-options/scope-a1').status_code==404
    configure(client,'demo:viewer',version=1,brands={'mode':'allowlist','values':['Scope Alpha'],'allow_unknown':True},categories={'mode':'allowlist','values':['Scope Food'],'allow_unknown':True})
    rows=client.get('/catalog-page').json()['items']
    assert {row['id'] for row in rows}=={'scope-a1','scope-a2','scope-empty','scope-white'}
    assert next(row for row in rows if row['id']=='scope-empty')['brand']==''
    assert client.get('/catalog-options/scope-empty').status_code==200


def test_cursor_policy_scope_revision_change_invalidates_without_relogin(client):
    seed(client);login(client,'viewer');configure(client,'demo:viewer',**scope())
    bookmark=client.get('/catalog-page',params={'limit':1}).json()['next_cursor'];assert bookmark
    configure(client,'demo:viewer',version=1,brands={'mode':'allowlist','values':['Scope Beta']},categories={'mode':'allowlist','values':['Scope Food']})
    stale=client.get('/catalog-page',params={'limit':1,'cursor':bookmark});assert stale.status_code==422
    assert {row['id'] for row in client.get('/catalog-page').json()['items']}=={'scope-b'}


def test_cost_permissions_are_checked_before_projection_preserve_catalog_writer_exception(client):
    seed(client);login(client,'viewer');configure(client,'demo:viewer',**scope())
    captured,hook=statements(client)
    try:
        for path in ('/catalog','/catalog-page','/catalog-options/scope-a1'):
            response=client.get(path);assert response.status_code==200
            payload=response.json();items=payload if isinstance(payload,list) else payload.get('items',[payload]);assert all('cost' not in row for row in items)
    finally:event.remove(client.app.state.engine,'before_cursor_execute',hook)
    sku_selects=[sql for sql in captured if ' from skus' in sql.replace('\n',' ')];assert sku_selects and all('skus.cost' not in sql for sql in sku_selects)
    login(client,'head');configure(client,'demo:head',denies=['finance.read'],**scope())
    assert client.get('/catalog-page').json()['items'][0]['cost']=='77.00'  # Existing catalog.write alternative.
    configure(client,'demo:head',version=1,denies=['finance.read','catalog.write'],**scope())
    captured,hook=statements(client)
    try:assert 'cost' not in client.get('/catalog').json()[0] and 'cost' not in client.get('/catalog-page').json()['items'][0]
    finally:event.remove(client.app.state.engine,'before_cursor_execute',hook)
    assert all('skus.cost' not in sql for sql in captured if ' from skus' in sql.replace('\n',' '))

@pytest.mark.parametrize('method,path,params',[
 ('GET','/catalog-page',{'unknown':'yes'}),('GET','/catalog-page',{'limit':101}),
 ('GET','/catalog-page',{'status':'unknown'}),('GET','/catalog-options/scope-a1',{'scope':'all'}),
 ('PUT','/catalog/scope-a1',{}),('POST','/catalog/scope-a1/archive',{}),('POST','/catalog',{}),
 ('POST','/catalog-export/xlsx',{}),
])
def test_no_prefix_write_export_unknown_query_exemptions_or_business_query(client,method,path,params):
    seed(client);login(client,'head');configure(client,'demo:head',**scope())
    captured,hook=statements(client)
    try:assert client.request(method,path,params=params,json={} if method!='GET' else None).status_code==403
    finally:event.remove(client.app.state.engine,'before_cursor_execute',hook)
    assert not any(' from skus' in sql.replace('\n',' ') or 'update skus' in sql for sql in captured)



def test_bearer_scope_uses_same_current_predicates_without_cookie_role_authority(client,monkeypatch):
    from apps.api import security
    seed(client)
    claims={'sub':'scope-bearer','tenant_id':'demo','realm_access':{'roles':['viewer']}}
    monkeypatch.setattr(security,'verified_claims',lambda token,audience:claims)
    configure(client,'scope-bearer',**scope())
    headers={'Authorization':'Bearer synthetic-scope-fixture'}
    response=client.get('/catalog-page',headers=headers);assert response.status_code==200
    assert {row['id'] for row in response.json()['items']}=={'scope-a1','scope-a2'}
    assert client.get('/catalog-options/scope-b',headers=headers).status_code==404
    configure(client,'scope-bearer',version=1,denies=['catalog.read'],**scope())
    assert client.get('/catalog-page',headers=headers).status_code==403
