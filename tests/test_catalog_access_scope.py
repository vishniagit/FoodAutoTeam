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


@pytest.mark.parametrize('method,path,params', [
    ('GET', '/v3/products', {'unknown': 'yes'}),
    ('GET', '/v3/products/catalog/choices', {}),
    ('PATCH', '/v2/products/scope-a1/data', {}),
    ('POST', '/catalog/scope-a1/archive', {}),
    ('POST', '/v3/quick-create/product', {}),
    ('POST', '/v3/products/export', {}),
])
def test_no_prefix_write_export_unknown_query_exemptions_or_business_query(client,method,path,params):
    seed(client);login(client,'head');configure(client,'demo:head',**scope())
    captured,hook=statements(client)
    try:assert client.request(method,path,params=params,json={} if method!='GET' else None).status_code==403
    finally:event.remove(client.app.state.engine,'before_cursor_execute',hook)
    assert not any(' from skus' in sql.replace('\n',' ') or 'update skus' in sql for sql in captured)
