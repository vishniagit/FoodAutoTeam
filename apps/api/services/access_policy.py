"""Server-only effective-context preparation. No mounted actor changes."""
from dataclasses import dataclass,field
from hashlib import sha256
import json
from typing import Literal
from pydantic import BaseModel,ConfigDict,Field,StrictBool,StrictStr,field_validator,model_validator
from ..security import PERMISSIONS,ROLES
CODES=frozenset().union(*(frozenset(value) for value in PERMISSIONS.values()))
_SEAL=object()
def digest(value):return sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def subject_hash(subject):
    if not isinstance(subject,str) or not subject:raise ValueError('Verified subject required')
    return sha256(subject.encode()).hexdigest()
class Scope(BaseModel):
    model_config=ConfigDict(extra='forbid')
    mode:Literal['all','allowlist']
    values:list[StrictStr]=Field(default_factory=list,max_length=100)
    allow_unknown:StrictBool=False
    @field_validator('values')
    @classmethod
    def labels(cls,value):
        if len(value)!=len(set(value)) or any(not 1<=len(v)<=120 or v!=v.strip() or any(ord(c)<32 for c in v) for v in value):raise ValueError('Exact bounded distinct labels required')
        return sorted(value)
    @model_validator(mode='after')
    def all_explicit(self):
        if self.mode=='all' and (self.values or self.allow_unknown):raise ValueError('All scope has no allowlist overrides')
        return self
class Configuration(BaseModel):
    model_config=ConfigDict(extra='forbid')
    grants:list[StrictStr]=Field(default_factory=list,max_length=100)
    denies:list[StrictStr]=Field(default_factory=list,max_length=100)
    blocked:StrictBool=False
    brands:Scope
    categories:Scope
    @field_validator('grants','denies')
    @classmethod
    def codes(cls,value):
        if len(value)!=len(set(value)) or any(v not in CODES for v in value):raise ValueError('Finite existing permission codes required')
        return sorted(value)
@dataclass(frozen=True)
class Dimension:
    mode:str
    values:frozenset[str]
    allow_unknown:bool
@dataclass(frozen=True)
class EffectiveContext:
    tenant_id:str
    subject_hash:str
    roles:frozenset[str]
    permissions:frozenset[str]
    brands:Dimension
    categories:Dimension
    blocked:bool
    policy_version:int
    policy_hash:str
    policy_state:str
    row_scope_active:bool=False
    role_bases:tuple[tuple[str,str],...]=()
    _seal:object=field(default=None,repr=False,compare=False)
def calculate(verified_actor,configuration=None,policy_version=0,role_policies=None,role_version=0):
    # Role policies are server-loaded; personal overrides cannot defeat a deny.
    roles=verified_actor.get('roles');tenant=verified_actor.get('tenant_id');subject=verified_actor.get('id')
    policies=role_policies or {}
    if not isinstance(roles,(list,tuple,set,frozenset)) or not roles or not isinstance(tenant,str) or not tenant:
        raise ValueError('Verified tenant and finite roles required')
    bases={};seed=set();role_denies=set()
    for role in roles:
        row=policies.get(role)
        base=row['base_role'] if row else role
        if base not in ROLES or row and row.get('archived') or role not in ROLES and not role.startswith('custom_'):
            raise ValueError('Unknown or archived role')
        bases[role]=base
        seed.update(PERMISSIONS[base])
        if row:
            grants=set(row['grants']);denies=set(row['denies'])
            if not (grants|denies)<=CODES or any('payroll' in code or code=='audit.write' or code.startswith('system.') for code in grants|denies):
                raise ValueError('Invalid role permission')
            seed.update(grants);role_denies.update(denies)
    hashed=subject_hash(subject);parsed=Configuration.model_validate(configuration) if configuration is not None else Configuration(brands=Scope(mode='all'),categories=Scope(mode='all'))
    if type(policy_version) is not int or policy_version<0 or (configuration is None)!=(policy_version==0) or type(role_version) is not int or role_version<0:
        raise ValueError('Explicit configured policy version required')
    codes=(seed|set(parsed.grants))-role_denies-set(parsed.denies)
    if parsed.blocked:codes=set()
    version=(role_version<<32)|policy_version
    configuration=parsed.model_dump(mode='json');key=digest({'tenant':tenant,'subject':hashed,'roles':sorted(roles),'version':version,'configuration':configuration,'role_policies':policies})
    return EffectiveContext(tenant,hashed,frozenset(roles),frozenset(codes),Dimension(parsed.brands.mode,frozenset(parsed.brands.values),parsed.brands.allow_unknown),Dimension(parsed.categories.mode,frozenset(parsed.categories.values),parsed.categories.allow_unknown),parsed.blocked,version,key,'configured' if version else 'legacy_default',False,tuple(sorted(bases.items())),_SEAL)

def trusted(context):
    if not isinstance(context,EffectiveContext) or context._seal is not _SEAL:raise ValueError('Server-generated context required')
    return context
def allowed(dimension,value):
    if value is not None and not isinstance(value,str):return False
    if dimension.mode=='all':return True
    if value is None or not value.strip():return dimension.allow_unknown
    return value in dimension.values
def sku_allowed(context,brand,category):
    context=trusted(context);return not context.blocked and allowed(context.brands,brand) and allowed(context.categories,category)
def require_scope_capability(context,capability):
    context=trusted(context)
    if context.blocked:raise PermissionError('Actor blocked by configured policy')
    restricted=context.brands.mode!='all' or context.categories.mode!='all'
    if restricted and capability not in {'sku_scoped','explicit_safe_global','access_management'}:raise PermissionError('Restricted scope unsupported; fail closed')
    return True
