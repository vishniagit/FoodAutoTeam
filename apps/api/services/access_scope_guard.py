"""Fail-closed actor guard, called only after verified actor authentication.

No request header/body may provide a capability or effective context. The central
actor calls resolve_for_verified_request before domain dependencies. Only the
three registered core catalog GET shapes have SKU-scoped business capability.
"""
from collections.abc import Mapping,Sequence
from typing import Literal
import re
from fastapi import HTTPException,Request
from sqlalchemy import and_,or_,false,func,inspect,select
from sqlalchemy.orm import Session
from sqlalchemy.orm.util import AliasedClass
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.sql import Select
from ..models import SKU
from .access_policy import EffectiveContext,Dimension,CODES,subject_hash,trusted,calculate
from .access_policy_runtime import resolve

Capability=Literal['self_identity','self_session','access_management','module_visibility','catalog_read','roles_management','unsupported']
# Mirrors Python str.strip's finite Unicode White_Space/control separators.
WHITESPACE=''.join(chr(value) for value in range(0x3100) if chr(value).isspace())
_HASH=re.compile(r'[a-f0-9]{64}')
_ID=re.compile(r'[A-Za-z0-9_-]{1,100}')

def clean_target(method:str,path:str,query:Sequence[tuple[str,str]])->bool:
    return (method in {'GET','POST','PUT','PATCH','DELETE','HEAD','OPTIONS'} and isinstance(path,str)
        and 1<=len(path)<=512 and path.startswith('/') and not any(value in path for value in ('%','\\','//','?','#'))
        and all(part not in {'.','..'} for part in path.split('/'))
        and len(query)<=10 and all(isinstance(key,str) and isinstance(value,str) and len(key)<=40 and len(value)<=2048 for key,value in query)
        and len({key for key,_ in query})==len(query))

def classify(method:str,path:str,query:Sequence[tuple[str,str]]=())->Capability:
    """Fixed exact routes, not a path-prefix or caller-supplied capability bypass."""
    if not clean_target(method,path,query):return 'unsupported'
    values=dict(query)
    parts=path.split('/')
    if path=='/v3/settings/roles' and method in {'GET','POST'} and not values:return 'roles_management'
    if len(parts) in {5,6} and parts[1:4]==['v3','settings','roles'] and re.fullmatch(r'[A-Za-z0-9_]{1,80}',parts[4]):
        if len(parts)==5 and method in {'GET','PATCH'} and set(values)<={'limit'}:return 'roles_management'
        if len(parts)==6 and parts[5] in {'preview','reset','archive','restore'} and method=='POST' and set(values)<={'reset'}:return 'roles_management'
    if method=='GET' and path in {'/me','/v3/me','/access-policies/me'} and not values:return 'self_identity'
    if method in {'GET','PUT'} and path=='/v2/settings/modules' and not values:return 'module_visibility'
    if method=='POST' and path in {'/auth/logout','/sessions/revoke-own'} and not values:return 'self_session'
    if method=='GET' and path=='/sessions' and set(values)<={'scope'} and values.get('scope','own')=='own':return 'self_session'
    if method=='GET' and path=='/access-policies/catalog' and not values:return 'access_management'
    if method=='POST' and path=='/access-policies/subject-reference' and not values:return 'access_management'
    if method=='GET' and path=='/catalog' and not values:return 'catalog_read'
    if method=='GET' and path=='/catalog-page' and set(values)<={'limit','cursor','status','q','category'}:
        valid_limit='limit' not in values or values['limit'].isascii() and values['limit'].isdigit() and 1<=int(values['limit'])<=100
        valid_cursor='cursor' not in values or 1<=len(values['cursor'])<=2048
        valid_status='status' not in values or values['status'] in {'draft','active','archived'}
        valid_q='q' not in values or 1<=len(values['q'])<=120 and bool(values['q'].strip())
        valid_category='category' not in values or 1<=len(values['category'])<=100
        if valid_limit and valid_cursor and valid_status and valid_q and valid_category:return 'catalog_read'
    if method=='GET' and path=='/v2/products' and set(values)<={'q','status','offset','limit','since','until'}:
        return 'catalog_read'
    v2parts=path.split('/')
    if method=='GET' and len(v2parts)==5 and v2parts[1:3]==['v2','products'] and _ID.fullmatch(v2parts[3]) and v2parts[4] in {'summary','data','channels','sales','stock'} and set(values)<={'since','until'}:
        return 'catalog_read'
    parts=path.split('/')
    if method=='GET' and len(parts)==3 and parts[1]=='catalog-options' and _ID.fullmatch(parts[2]) and not values:return 'catalog_read'
    if len(parts)==3 and parts[1]=='access-policies' and _HASH.fullmatch(parts[2]) and method in {'GET','PUT'} and not values:return 'access_management'
    if len(parts)==4 and parts[1]=='access-policies' and method=='GET':
        if _HASH.fullmatch(parts[2]) and parts[3]=='history' and set(values)<={'limit','cursor'}:return 'access_management'
        if parts[2]=='evidence' and _ID.fullmatch(parts[3]) and not values:return 'access_management'
    return 'unsupported'

def checked(context:EffectiveContext)->EffectiveContext:
    try:return trusted(context)
    except (TypeError,ValueError):raise HTTPException(403,'Нужен серверный проверенный контекст доступа') from None

def effective_permissions(context:EffectiveContext)->frozenset[str]:
    return checked(context).permissions

def require_permission(context:EffectiveContext,permission:str)->None:
    context=checked(context)
    if permission not in CODES or permission not in context.permissions or context.blocked:
        raise HTTPException(403,'Недостаточно текущих прав')

def enforce(context:EffectiveContext,method:str,path:str,query:Sequence[tuple[str,str]]=())->Capability:
    context=checked(context);capability=classify(method,path,query)
    restricted=context.brands.mode!='all' or context.categories.mode!='all'
    if capability in {'self_identity','self_session'}:return capability
    if capability=='module_visibility':
        if method=='PUT':require_permission(context,'team.write')
        return capability
    if capability=='catalog_read':
        require_permission(context,'catalog.read');return capability
    bases={dict(context.role_bases).get(role,role) for role in context.roles}
    if capability=='roles_management':
        if not bases & {'head','admin'} or context.blocked:raise HTTPException(403,'Управление ролями недоступно')
        return capability
    if capability=='access_management':
        if 'admin' not in bases or 'team.write' not in context.permissions or context.blocked:raise HTTPException(403,'Управление политикой недоступно')
        return capability
    if context.blocked or restricted:raise HTTPException(403,'Область доступа ещё не поддерживается этим маршрутом')
    return capability

def enforce_request(context:EffectiveContext,request:Request)->Capability:
    # Query duplicates stay visible. No x-scope, actor/context state or JSON read.
    return enforce(context,request.method,request.url.path,request.query_params.multi_items())

def resolve_for_verified_request(db:Session,verified_actor:Mapping[str,object],request:Request)->EffectiveContext:
    """Server integration boundary: verified_actor MUST be security.actor result.

    This function performs no token validation itself. It ignores client-provided
    permission/context fields; roles and tenant must already be authenticated.
    Resolve each request; do not reuse a session-cached policy after revocation.
    """
    context=resolve(db,dict(verified_actor));enforce_request(context,request);return context

def bind_effective_actor(verified_actor:Mapping[str,object],context:EffectiveContext)->dict:
    """Preserve identity/roles, expose a sealed context for future central checks."""
    context=checked(context)
    roles=verified_actor.get('roles')
    try:identity=subject_hash(verified_actor.get('id'))
    except ValueError:raise HTTPException(403,'Идентичность контекста не совпадает') from None
    if verified_actor.get('tenant_id')!=context.tenant_id or identity!=context.subject_hash or not isinstance(roles,(list,tuple,set,frozenset)) or frozenset(roles)!=context.roles:
        raise HTTPException(403,'Идентичность контекста не совпадает')
    return {**verified_actor,'roles':sorted(context.roles),'permissions':sorted(context.permissions),'_access_context':context}

def dimension_predicate(dimension:Dimension,column,dialect:str)->ColumnElement[bool]:
    if dimension.mode=='all':return column.is_not(None)|column.is_(None)
    exact=column.in_(sorted(dimension.values)) if dimension.values else false()
    if not dimension.allow_unknown:return exact
    trimmed=func.btrim(column,WHITESPACE) if dialect=='postgresql' else func.trim(column,WHITESPACE)
    return or_(exact,column.is_(None),trimmed=='')

def sku_predicates(db:Session,context:EffectiveContext,sku:type[SKU]|AliasedClass[SKU]=SKU)->tuple[ColumnElement[bool],...]:
    context=checked(context)
    if inspect(sku).mapper.class_ is not SKU:raise ValueError('Actual SKU table or alias required')
    dialect=db.get_bind().dialect.name
    if dialect not in {'sqlite','postgresql'}:raise HTTPException(503,'Область доступа не поддерживает этот SQL диалект')
    return (sku.tenant_id==context.tenant_id,false() if context.blocked else and_(dimension_predicate(context.brands,sku.brand,dialect),dimension_predicate(context.categories,sku.category,dialect)))

def visible_sku_ids(db:Session,context:EffectiveContext,sku:type[SKU]|AliasedClass[SKU]=SKU)->Select:
    """Safe identity projection; where is applied before any caller COUNT/LIMIT."""
    return select(sku.id).where(*sku_predicates(db,context,sku))


def context_for_actor(user:Mapping[str,object])->EffectiveContext:
    """Mounted HTTP actor is sealed. Legacy direct/internal callers keep roles.

    No supplied plain permissions field is authority; a supplied invalid context
    never falls back to legacy roles. HTTP callers cannot choose this fallback.
    """
    if '_access_context' not in user:
        try:return calculate(user)
        except (TypeError,ValueError):raise HTTPException(403,'Проверенная идентичность недоступна') from None
    context=checked(user['_access_context'])
    roles=user.get('roles')
    try:identity=subject_hash(user.get('id'))
    except ValueError:raise HTTPException(403,'Идентичность контекста не совпадает') from None
    if context.tenant_id!=user.get('tenant_id') or context.subject_hash!=identity or not isinstance(roles,(list,tuple,set,frozenset)) or not frozenset(roles)<=context.roles:
        raise HTTPException(403,'Идентичность контекста не совпадает')
    return context


def has_whole_workspace(user):
    context = context_for_actor(user)
    return not context.blocked and context.brands.mode == context.categories.mode == 'all'
