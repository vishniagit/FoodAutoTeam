"""Unregistered access guard: no working API behavior changes."""
from dataclasses import replace
import pytest
from fastapi import HTTPException,Request
from sqlalchemy import select,func,event,MetaData
from sqlalchemy.orm import Session,aliased
from apps.api.models import SKU
from apps.api.services import access_policy as pure,access_policy_runtime as runtime,access_scope_guard as guard
from tests.test_access_policy_preparation import app,actor,body,config


def limited(**changes):return pure.calculate(actor('buyer','buyer-subject'),config(**{'brands':{'mode':'allowlist','values':['Alpha']},'categories':{'mode':'allowlist','values':['Food']},**changes}),1)
def request(path,method='GET',query=b''):
    return Request({'type':'http','http_version':'1.1','scheme':'http','server':('test',80),'client':('127.0.0.1',123),'method':method,'root_path':'','path':path,'raw_path':path.encode(),'query_string':query,'headers':[(b'x-scope-capability',b'sku_scoped')]})
@pytest.mark.parametrize('method,path,query',[
 ('GET','/me',()),('GET','/access-policies/me',()),('POST','/auth/logout',()),
 ('GET','/sessions',()),('GET','/sessions',(('scope','own'),)),('POST','/sessions/revoke-own',()),
])
def test_explicit_identity_session_allowlist_for_restricted_and_blocked(method,path,query):
    assert guard.enforce(limited(),method,path,query) in {'self_identity','self_session'}
    assert guard.enforce(limited(blocked=True),method,path,query) in {'self_identity','self_session'}

@pytest.mark.parametrize('method,path,query',[
 ('GET','/catalog',(('unexpected','true'),)),('GET','/catalog-page',(('limit','101'),)),('GET','/finance/report',()),
 ('POST','/sessions/oidc/other/revoke',()),('GET','/sessions',(('scope','tenant'),)),
 ('GET','/sessions',(('scope','own'),('scope','tenant'))),('GET','/sessions',(('capability','safe'),)),
 ('GET','/me/',()),('POST','/me',()),('HEAD','/me',()),('GET','//me',()),
 ('GET','/x/../me',()),('GET','/%6de',()),('GET','/me?capability=safe',()),
 ('GET','/access-policies-private/me',()),('GET','/sessions%2f',()),
])
def test_all_unsupported_routes_fail_closed(method,path,query):
    with pytest.raises(HTTPException) as error:guard.enforce(limited(),method,path,query)
    assert error.value.status_code==403

@pytest.mark.parametrize('method,path,query',[
 ('GET','/access-policies/catalog',()),('POST','/access-policies/subject-reference',()),
 ('GET','/access-policies/'+'a'*64,()),('PUT','/access-policies/'+'a'*64,()),
 ('GET','/access-policies/'+'a'*64+'/history',(('limit','25'),('cursor','bookmark'))),
 ('GET','/access-policies/evidence/event-1',()),
])
def test_management_allowlist_never_grants_admin_authority(method,path,query):
    configuration=config(brands={'mode':'allowlist','values':[]},grants=['team.write'])
    for role in ('buyer','head','viewer'):
        with pytest.raises(HTTPException):guard.enforce(pure.calculate(actor(role),configuration,1),method,path,query)
    assert guard.enforce(pure.calculate(actor(),configuration,1),method,path,query)=='access_management'
    with pytest.raises(HTTPException):guard.enforce(pure.calculate(actor(),config(denies=['team.write']),1),method,path,query)


def test_context_dictionary_and_request_header_state_not_authority():
    forged={'roles':['admin'],'permissions':['team.write'],'brands':{'mode':'all'}}
    with pytest.raises(HTTPException):guard.enforce(forged,'GET','/catalog')
    c=limited();r=request('/finance/report');r.state.context=forged
    with pytest.raises(HTTPException):guard.enforce_request(c,r)
    with pytest.raises(HTTPException):guard.enforce(replace(c,_seal=None),'GET','/me')


def test_legacy_unrestricted_does_not_expand_existing_route_permissions():
    c=pure.calculate(actor('viewer'))
    assert guard.enforce(c,'GET','/finance/report')=='unsupported'
    with pytest.raises(HTTPException):guard.require_permission(c,'finance.read')
    assert 'finance.read' not in guard.effective_permissions(c)
    with pytest.raises(HTTPException):guard.require_permission(c,'invented.permission')


def test_actor_adapter_binds_actual_identity_roles_tenant_and_seal():
    user=actor('buyer','buyer-subject');user['permissions']=['finance.read'];c=limited()
    adapted=guard.bind_effective_actor(user,c)
    assert adapted['_access_context'] is c and adapted['id']==user['id'] and 'finance.read' not in adapted['permissions']
    for changed in ({'tenant_id':'foreign'},{'id':'other'},{'roles':['admin']}):
        with pytest.raises(HTTPException):guard.bind_effective_actor({**user,**changed},c)


def seed_skus(engine):
    metadata=MetaData();table=SKU.__table__.to_metadata(metadata);table.c.brand.nullable=True;table.c.category.nullable=True;table.create(engine)
    with engine.begin() as db:
        db.execute(table.insert(),[{'id':identity,'tenant_id':tenant,'code':identity,'name':'Label','category':category,'brand':brand,'stock':0,'price':7,'cost':3,'version':1} for identity,tenant,brand,category in (
            ('1-hidden','one','Other','Food'),('2-visible','one','Alpha','Food'),('3-wrong-category','one','Alpha','Other'),
            ('4-foreign','other','Alpha','Food'),('5-null','one',None,None),('6-unicode','one','\u00a0\u2003','\t\n'),('7-case','one','alpha','Food'))])


def test_sql_exact_and_before_count_limit_with_alias_and_empty_deny_all(app):
    _,engine,_=app;seed_skus(engine)
    with Session(engine) as db:
        c=limited();query=guard.visible_sku_ids(db,c)
        assert db.scalar(select(func.count()).select_from(query.subquery()))==1
        assert db.scalars(query.order_by(SKU.id).limit(1)).all()==['2-visible']
        alias=aliased(SKU);assert db.scalars(guard.visible_sku_ids(db,c,alias)).all()==['2-visible']
        empty=limited(brands={'mode':'allowlist','values':[]})
        assert db.scalars(guard.visible_sku_ids(db,empty)).all()==[]
        assert db.scalars(guard.visible_sku_ids(db,limited(blocked=True))).all()==[]


def test_unknown_unicode_whitespace_matches_pure_scope_and_tenant(app):
    _,engine,_=app;seed_skus(engine)
    c=limited(brands={'mode':'allowlist','values':['Alpha'],'allow_unknown':True},categories={'mode':'allowlist','values':['Food'],'allow_unknown':True})
    with Session(engine) as db:
        ids=set(db.scalars(guard.visible_sku_ids(db,c)))
        expected={row.id for row in db.scalars(select(SKU).where(SKU.tenant_id=='one')) if pure.sku_allowed(c,row.brand,row.category)}
        assert ids==expected=={'2-visible','5-null','6-unicode'}


def test_fresh_resolve_rejects_before_any_domain_sku_query_and_no_client_override(app):
    _,engine,_=app
    with Session(engine) as db:
        runtime.save(db,actor(),pure.subject_hash('buyer-subject'),runtime.Input.model_validate(body(configuration=config(brands={'mode':'allowlist','values':['Alpha']}))));db.commit()
    statements=[]
    def capture(conn,cursor,sql,parameters,context,many):statements.append(sql)
    event.listen(engine,'before_cursor_execute',capture)
    with Session(engine) as db:
        with pytest.raises(HTTPException) as error:guard.resolve_for_verified_request(db,{**actor('buyer','buyer-subject'),'permissions':['finance.read'],'_access_context':pure.calculate(actor())},request('/finance/report'))
        assert error.value.status_code==403
    event.remove(engine,'before_cursor_execute',capture)
    assert statements and not any(' skus' in sql for sql in statements)


def test_module_visibility_is_available_for_rendering_but_writes_require_team_management():
    assert guard.enforce(limited(), 'GET', '/v2/settings/modules') == 'module_visibility'
    assert guard.enforce(limited(blocked=True), 'GET', '/v2/settings/modules') == 'module_visibility'
    with pytest.raises(HTTPException):
        guard.enforce(limited(), 'PUT', '/v2/settings/modules')
    manager = pure.calculate(actor('head'), config(brands={'mode': 'allowlist', 'values': ['Alpha']}), 1)
    assert guard.enforce(manager, 'PUT', '/v2/settings/modules') == 'module_visibility'
    for method, path, query in [('GET', '/v2/settings/modules/', ()), ('POST', '/v2/settings/modules', ()),
                                ('GET', '/v2/settings/modules', (('tenant', 'other'),))]:
        with pytest.raises(HTTPException):
            guard.enforce(limited(), method, path, query)
