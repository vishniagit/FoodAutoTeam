from datetime import timedelta
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from apps.api.domains.paged_lists import router
from apps.api.models import Base,SKU,now
from apps.api.security import actor,ROLES


@pytest.fixture
def options_api():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        for identity,tenant,status,age in [('older','one','active',2),('newer','one','draft',1),('archived','one','archived',3),('foreign','two','active',1)]:
            db.add(SKU(id=identity,tenant_id=tenant,code=identity.upper(),name='Товар '+identity,category='A',stock=0,price=12345,cost=9876,status=status,created_at=now()-timedelta(days=age)))
        db.commit()
    user={'id':'synthetic','tenant_id':'one','roles':['designer'],'demo':False}
    app=FastAPI();app.state.engine=engine;app.include_router(router);app.dependency_overrides[actor]=lambda:user
    with TestClient(app) as client:yield client,engine,user
    engine.dispose()


@pytest.mark.parametrize('role',ROLES)
def test_lookup_minimal_shape_even_financial_roles(options_api,role):
    client,_,user=options_api;user['roles']=[role]
    response=client.get('/catalog-options/older')
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert response.json()=={'id':'older','code':'OLDER','name':'Товар older','version':1,'status':'active'}
    assert not {'price','cost','stock','tenant_id','channels'} & response.json().keys()


def test_selected_outside_page_and_archived_metadata(options_api):
    client,engine,_=options_api
    first=client.get('/catalog-page?limit=1').json()
    assert first['items'][0]['id']=='newer'
    assert client.get('/catalog-options/older').json()['id']=='older'
    assert client.get('/catalog-options/archived').json()['status']=='archived'
    with Session(engine) as db:
        sku=db.get(SKU,'older');sku.name='Изменённый товар';sku.version=2;db.commit()
    assert client.get('/catalog-options/older').json()['version']==2


def test_tenant_unknown_permission_and_id_bounds(options_api):
    client,_,user=options_api
    for identity in ('foreign','absent',"one' OR '1'='1"):
        assert client.get('/catalog-options/'+identity).status_code==404
    assert client.get('/catalog-options/'+'x'*101).status_code==422
    user['roles']=[];assert client.get('/catalog-options/older').status_code==403
    user['roles']=['designer'];user['tenant_id']='two'
    assert client.get('/catalog-options/older').status_code==404
    assert client.get('/catalog-options/foreign').status_code==200


def test_sql_projection_omits_all_financial_columns(options_api):
    client,engine,_=options_api;queries=[]
    def capture(connection,cursor,statement,parameters,context,executemany):queries.append(statement)
    event.listen(engine,'before_cursor_execute',capture)
    try:assert client.get('/catalog-options/older').status_code==200
    finally:event.remove(engine,'before_cursor_execute',capture)
    assert len(queries)==1
    columns=queries[0].split('FROM')[0]
    assert all(name in columns for name in ['skus.id','skus.code','skus.name','skus.version','skus.status'])
    assert all(name not in columns for name in ['skus.price','skus.cost','skus.stock','skus.category','skus.brand'])
    assert 'skus.tenant_id =' in queries[0] and 'skus.id =' in queries[0]
