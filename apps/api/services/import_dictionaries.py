"""Tenant dictionaries over cash keys and SKU strings, with reviewed merges."""
import hashlib
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU
from ..import_models import DictionaryEntry
from ..opex_models import CashCategory, OpexEntry, CashRule, CashRecurring, CashMonthlyPlan
from ..security import permissions
from . import cash_categories
from .audit import log
from .operations import claim
from .sku_matrix import digest


def right(kind):
    if kind not in ('cash','brands','categories'): raise HTTPException(404, 'Справочник не найден')
    return 'finance' if kind == 'cash' else 'catalog'


def allowed(user, kind, write=False):
    if right(kind)+('.write' if write else '.read') not in permissions(user): raise HTTPException(403, 'Нет права на справочник')
    from .calculation_center import whole_workspace
    whole_workspace(user)


def identity(tenant, kind, key):
    return hashlib.sha256((tenant+'\0'+kind+'\0'+key).encode()).hexdigest()[:40]


def references(db, user, kind, key):
    tenant = user['tenant_id']
    if kind != 'cash':
        column = SKU.brand if kind == 'brands' else SKU.category
        return {'skus': list(db.scalars(select(SKU).where(SKU.tenant_id == tenant, column == key).order_by(SKU.id).with_for_update()))}
    result = {}
    for model in (OpexEntry, CashRule, CashRecurring, CashMonthlyPlan):
        result[model.__tablename__] = list(db.scalars(select(model).where(model.tenant_id == tenant, model.category_code == key).order_by(model.id).with_for_update()))
    return result


def listing(db, user, kind, q=''):
    allowed(user, kind)
    tenant = user['tenant_id']
    meta = {r.key:r for r in db.scalars(select(DictionaryEntry).where(DictionaryEntry.tenant_id == tenant, DictionaryEntry.kind == kind))}
    specs = {}
    if kind == 'cash':
        from .cash_import import CATEGORIES
        from .cash_ledger import can_payroll
        keys = set(CATEGORIES) | set(db.scalars(select(CashCategory.code).where(CashCategory.tenant_id == tenant)))
        payroll = can_payroll(db,user)
        specs = {k:s for k in keys if (s:=cash_categories.spec(db,tenant,k)) and (payroll or s['kind'] != 'salary')}
        values = {k:v['name'] for k,v in specs.items()}
    else:
        column = SKU.brand if kind == 'brands' else SKU.category
        values = {v:v for v in db.scalars(select(column).where(SKU.tenant_id == tenant, column != '').distinct())}
        values.update({k:r.name for k,r in meta.items()})
    items = []
    for key, name in values.items():
        row, spec = meta.get(key), specs.get(key)
        item = dict(id=row.id if row else identity(tenant,kind,key), key=key, name=spec['name'] if spec else row.name if row else name,
                    version=(row.version if row else 0)+(spec['version'] if spec else 0),
                    archived=not spec['active'] if spec else row.archived if row else False,
                    position=row.position if row else 0, builtin=kind == 'cash' and key in CATEGORIES,
                    references=sum(len(v) for v in references(db,user,kind,key).values()))
        if not q or q.casefold() in (item['name']+' '+key).casefold(): items.append(item)
    return dict(items=sorted(items,key=lambda r:(r['position'],r['name'].casefold())), can_write=right(kind)+'.write' in permissions(user))


def owned(db, user, kind, identity_value):
    item = next((x for x in listing(db,user,kind)['items'] if x['id'] == identity_value), None)
    if not item: raise HTTPException(404, 'Запись не найдена в вашей организации')
    return item


def metadata(db, user, kind, item):
    row = db.scalar(select(DictionaryEntry).where(DictionaryEntry.tenant_id == user['tenant_id'], DictionaryEntry.kind == kind, DictionaryEntry.key == item['key']).with_for_update())
    if not row:
        row = DictionaryEntry(id=item['id'], tenant_id=user['tenant_id'], kind=kind, key=item['key'], name=item['name'])
        db.add(row); db.flush()
    return row


def lock(db, user, kind):
    allowed(user,kind,True)
    if kind == 'cash':
        from .cash_ledger import ledger_lock
        ledger_lock(db,user['tenant_id'])
    else:
        from .catalog_code_reservation import writer_lease
        writer_lease(db)


def create(db, user, kind, body):
    lock(db,user,kind)
    if any(r['name'].casefold() == body.name.casefold() for r in listing(db,user,kind)['items']): raise HTTPException(409,'Такое значение уже есть')
    key = 'custom_'+uuid4().hex[:24] if kind == 'cash' else body.name
    if kind == 'cash':
        cash_categories.save(db,user,dict(code=key,name=body.name,kind=body.kind))
    item = dict(id=identity(user['tenant_id'],kind,key),key=key,name=body.name)
    row = metadata(db,user,kind,item)
    log(db,user,'dictionary.created',dict(kind=kind,id=row.id))
    return owned(db,user,kind,row.id)


def edit(db, user, kind, identity_value, body):
    lock(db,user,kind); item = owned(db,user,kind,identity_value)
    if item['version'] != body.version: raise HTTPException(409,'Запись справочника изменилась')
    if item['builtin'] and body.archived is not None: raise HTTPException(422,'Встроенной статье можно изменить только подпись и порядок')
    if body.name is not None and any(r['id'] != item['id'] and r['name'].casefold() == body.name.casefold() for r in listing(db,user,kind)['items']): raise HTTPException(409,'Такое значение уже есть; используйте объединение')
    row = metadata(db,user,kind,item); claim(db,row,row.version)
    if kind == 'cash' and (body.name is not None or body.archived is not None):
        spec = cash_categories.spec(db,user['tenant_id'],item['key'])
        cash_categories.save(db,user,dict(spec, name=body.name or item['name'], active=not body.archived if body.archived is not None else spec['active']), item['key'])
    if body.name is not None:
        if kind != 'cash':
            refs = references(db,user,kind,item['key'])['skus']
            for sku in refs:
                claim(db,sku,sku.version); setattr(sku,'brand' if kind == 'brands' else 'category',body.name)
            row.key = body.name
        row.name = body.name
    if body.archived is not None: row.archived = body.archived
    if body.position is not None: row.position = body.position
    db.flush(); log(db,user,'dictionary.updated',dict(kind=kind,id=row.id,before=item,version=row.version))
    invalidate(db,user,kind)
    return owned(db,user,kind,row.id)


def merge_preview(db, user, kind, source_id, destination_id):
    lock(db,user,kind)
    source, destination = owned(db,user,kind,source_id), owned(db,user,kind,destination_id)
    if source_id == destination_id or source['archived'] or destination['archived']: raise HTTPException(422,'Выберите две разные активные записи')
    if source['builtin']: raise HTTPException(422,'Встроенную статью нельзя архивировать или объединять с другой')
    if kind == 'cash':
        a,b = [cash_categories.spec(db,user['tenant_id'],x['key']) for x in (source,destination)]
        if any(a[k] != b[k] for k in ('kind','direction','pnl_code')): raise HTTPException(422,'Объединение разрешено только для одинакового учётного назначения')
    refs = references(db,user,kind,source['key'])
    snapshot = {k:[(r.id,r.version) for r in v] for k,v in refs.items()}
    counts = {k:len(v) for k,v in refs.items()}
    return dict(count=sum(counts.values()), tables=counts, preview_hash=digest(dict(source=source,destination=destination,rows=snapshot)))


def merge(db, user, kind, identity_value, body):
    impact = merge_preview(db,user,kind,identity_value,body.destination)
    if body.preview_hash != impact['preview_hash']: raise HTTPException(409,'Повторите предпросмотр: записи или ссылки изменились')
    source,destination = [owned(db,user,kind,i) for i in (identity_value,body.destination)]
    metadata(db,user,kind,source)
    source = owned(db,user,kind,identity_value)
    refs = references(db,user,kind,source['key'])
    for table, rows in refs.items():
        for row in rows:
            if kind == 'cash':
                if isinstance(row,OpexEntry):
                    from .platform_finance import edit_expense
                    from ..domains.platform_v3.ops_schemas import ExpensePatch
                    spec = cash_categories.spec(db,user['tenant_id'],destination['key'])
                    edit_expense(db,user,row.id,ExpensePatch(version=row.version,category_code=destination['key'],kind=spec['kind']))
                else:
                    if isinstance(row,CashMonthlyPlan):
                        from .pnl_period_lock import assert_month_open
                        assert_month_open(db,user['tenant_id'],row.period)
                    claim(db,row,row.version); row.category_code = destination['key']
                    if hasattr(row,'category'): row.category = destination['name']
            else:
                claim(db,row,row.version); setattr(row,'brand' if kind == 'brands' else 'category',destination['key'])
    from ..domains.platform_v3.import_schemas import DictionaryEdit
    edit(db,user,kind,identity_value,DictionaryEdit(version=source['version'],archived=True))
    log(db,user,'dictionary.merged',dict(kind=kind,source=identity_value,destination=body.destination,**impact))
    db.flush(); invalidate(db,user,kind); return impact


def invalidate(db, user, kind):
    if kind == 'cash':
        from .platform_finance_input import invalidate as finance
        finance(db,user)
    else:
        from .operations import emit
        emit(db,user['tenant_id'],'catalog.changed',{'source':'dictionary'})
