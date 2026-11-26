"""Extended Excel rows: preview, provenance, version checks and atomic rows."""
from datetime import date
from decimal import Decimal
from uuid import uuid4
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from . import product_policy_defaults
from ..models import SKU
from ..food_models import FoodSpecification
from ..workspace_models import QualityDocument, ImportBatch, ProductLink
from ..sku_attribute_models import SKUAttribute
from ..security import permissions
from . import sku_attributes
from .sku_matrix import digest
from .operations import claim, emit
from .audit import log

FOOD = {'ingredients','allergens','energy_kcal','protein_g','fat_g','carbs_g','net_weight_g','shelf_life_days','storage','manufacturer_name','manufacturer_address','source_note'}
DOC = {'document_kind','document_number','document_from','document_until','document_url'}
EXTRA_FIELDS = FOOD | set(sku_attributes.KEYS) | DOC
BASE = {'code','name','category','brand','ean','price','cost','stock'}


def values(facts):
    from ..domains.food_specs import SpecInput
    food = {k:v.strip() for k,v in facts.items() if k in FOOD and v.strip()}
    if 'allergens' in food:
        food['allergens'] = [] if food['allergens'].lower() in ('нет','none','-') else [a.strip() for a in food['allergens'].split(';') if a.strip()]
    for k in ('energy_kcal','protein_g','fat_g','carbs_g','net_weight_g'):
        if k in food: food[k] = food[k].replace(',', '.')
    if food: food = SpecInput(version=0, **food).model_dump(exclude={'version'}, exclude_none=True)
    attrs = {}
    for key, config in sku_attributes.KEYS.items():
        raw = facts.get(key, '').strip()
        if not raw: continue
        if config['value_type'] == 'integer':
            if not raw.isdigit() or not config['min'] <= int(raw) <= config['max']: raise ValueError(f'{key}: требуется целое число от {config["min"]} до {config["max"]}')
            attrs[key] = int(raw)
        elif config['value_type'] == 'boolean':
            if raw.lower() not in ('да','нет','true','false','1','0'): raise ValueError(f'{key}: укажите да или нет')
            attrs[key] = raw.lower() in ('да','true','1')
        else:
            if not 3 <= len(raw) <= 500: raise ValueError(f'{key}: текст от 3 до 500 символов')
            attrs[key] = raw
    doc = {k:facts.get(k,'').strip() for k in DOC}
    if any(doc.values()):
        if not all(doc.values()): raise ValueError('Документ: заполните тип, номер, даты и ссылку')
        if doc['document_kind'] not in ('declaration','certificate','test_report'): raise ValueError('Тип документа: declaration, certificate или test_report')
        if not doc['document_url'].startswith('https://') or len(doc['document_url'])>500: raise ValueError('Документ: нужна HTTPS-ссылка до 500 символов')
        if not 2 <= len(doc['document_number']) <= 120: raise ValueError('Документ: номер от 2 до 120 символов')
        if date.fromisoformat(doc['document_from']) > date.fromisoformat(doc['document_until']): raise ValueError('Документ: окончание раньше начала')
    else: doc = {}
    return food, attrs, doc


def validate_extras(facts, user):
    try:
        _, attrs, doc = values(facts)
        for key in attrs: sku_attributes.authorize(user, key)
        if doc and 'compliance.write' not in permissions(user): raise ValueError('Для импорта документов нужно право compliance.write')
    except (ValueError, ValidationError, HTTPException) as error:
        return [{'field':'extended', 'message':str(error.detail) if isinstance(error,HTTPException) else str(error)}]
    return []


def source_hash(db, user, body, base):
    if not set(body.mapping) & EXTRA_FIELDS: return base
    rows = []
    for model, fields in [(FoodSpecification, ('id','version')), (SKUAttribute, ('id','version')), (QualityDocument, ('id','updated_at'))]:
        rows.extend((model.__tablename__, *(str(getattr(r,k)) for k in fields)) for r in db.scalars(select(model).where(model.tenant_id==user['tenant_id']).order_by(model.id)))
    return digest({'base':base,'extended':rows})


def changes(db, user, sku, facts):
    food, attrs, doc = {}, {}, {}
    try: food, attrs, doc = values(facts)
    except (ValueError,ValidationError): pass
    current_food = db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id==user['tenant_id'],FoodSpecification.sku_id==sku.id)) if food else None
    current_attrs = {r.key:r.value for r in db.scalars(select(SKUAttribute).where(SKUAttribute.tenant_id==user['tenant_id'],SKUAttribute.sku_id==sku.id))} if attrs else {}
    result=[]
    for key,value in facts.items():
        if key in ('price','cost') and 'finance.read' not in permissions(user): continue
        if not value.strip(): continue
        before = getattr(sku,key,None) if key in BASE else getattr(current_food,key,None) if key in FOOD and current_food else current_attrs.get(key) if key in attrs else None
        after = food.get(key, attrs.get(key,value))
        if str(before) != str(after): result.append({'field':key,'before':None if before is None else str(before),'after':str(after)})
    return result


def apply_rows(body, user, db):
    from ..domains.sku_matrix import preview_data, STREAM
    from ..domains.catalog import ProductInput, invalidate_approvals
    from ..domains.food_specs import SpecInput, write_spec, owned_spec
    from ..services.catalog_code_reservation import writer_lease, guard_codes
    writer_lease(db)
    request_hash = digest(body.model_dump())
    previous=db.scalar(select(ImportBatch).where(ImportBatch.tenant_id==user['tenant_id'],ImportBatch.stream==STREAM,ImportBatch.source_key==body.idempotency_key))
    if previous:
        if previous.payload_hash!=request_hash: raise HTTPException(409,'Ключ импорта использован для другого запроса')
        return {**previous.payload['result'],'unchanged':True}
    _, preliminary, _, _, _ = preview_data(db,user,body)
    selected_rows={r['row']:r for r in preliminary}
    codes=[selected_rows[s.row]['product'].code for s in body.selections if s.mode=='create' and s.row in selected_rows and selected_rows[s.row]['product']]
    for selection in body.selections:
        if selection.mode == 'update' and selection.row in selected_rows:
            before = next((s for s in db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==selection.sku_id))), None)
            if before: guard_codes(db,user['tenant_id'],[before.code,selected_rows[selection.row]['facts'].get('code') or before.code],existing_sku_id=before.id)
    if codes: guard_codes(db,user['tenant_id'],codes)
    parsed, records, skus, links, catalog_hash = preview_data(db,user,body,lock=True)
    if parsed['source_sha256']!=body.source_sha256 or catalog_hash!=body.catalog_hash: raise HTTPException(409,'Источник или данные изменились. Повторите сверку')
    rows={r['row']:r for r in records}; by_id={s.id:s for s in skus}; seen=set(); targets=set()
    result={'created':0,'existing':0,'updated':0,'suggested':0,'skipped':0,'failed':0,'rows':[]}
    for selection in body.selections:
        if selection.row in seen or selection.row not in rows: raise HTTPException(422,'Повтор или неизвестная строка')
        seen.add(selection.row)
        if selection.mode=='skip': result['skipped']+=1; continue
        row=rows[selection.row]
        try:
            with db.begin_nested():
                if row['defects']: raise HTTPException(422,'; '.join(d['message'] for d in row['defects']))
                facts=row['facts']; sku=by_id.get(selection.sku_id)
                if selection.mode=='create':
                    if not row['product']: raise HTTPException(422,'Не заполнены обязательные поля нового товара')
                    sku=product_policy_defaults.initialize(db, SKU(tenant_id=user['tenant_id'],**row['product'].model_dump())); db.add(sku);db.flush()
                    emit(db,user['tenant_id'],'sku.created',{'sku_id':sku.id,'code':sku.code})
                else:
                    if not sku: raise HTTPException(404,'Товар не найден')
                    if sku.id in targets: raise HTTPException(422,'Для обновления одного товара выберите одну строку')
                    if sku.version!=selection.sku_version: raise HTTPException(409,'Товар изменился')
                    if sku.status=='archived': raise HTTPException(409,'Архивный товар нельзя изменять')
                if selection.mode=='update':
                    if any(facts.get(key,'').strip() for key in ('price','cost')) and 'finance.write' not in permissions(user):
                        raise HTTPException(403,'Для изменения цены и себестоимости уберите денежные колонки или запросите право finance.write')
                    # Retain server values during a structural write. They are
                    # neither loaded by preview nor returned to a nonfinancial actor.
                    db.refresh(sku, attribute_names=['price','cost'])
                    current={k:getattr(sku,k) for k in ProductInput.model_fields}
                    current.update({k:(v.replace(',','.') if k in ('price','cost') else v) for k,v in facts.items() if k in BASE and v.strip()})
                    product=ProductInput.model_validate(current)
                    changed = any(getattr(sku,k)!=v for k,v in product.model_dump().items())
                    if changed:
                        previous_code = sku.code
                        claim(db,sku,selection.sku_version)
                        for key,value in product.model_dump().items():setattr(sku,key,value)
                        if sku.code != previous_code:
                            from ..catalog_matrix_models import SKUCodeAlias
                            from .catalog_codes import lookup_key, remember
                            alias = db.get(SKUCodeAlias, (sku.tenant_id, sku.code))
                            if alias is not None:
                                db.delete(alias)
                            if lookup_key(previous_code) != sku.code:
                                remember(db, user, sku, previous_code, 'legacy_matrix')
                            log(db, user, 'catalog.updated', {'id': sku.id, 'source': 'legacy_matrix',
                                'changes': {'code': {'before': previous_code, 'after': sku.code}}})
                        if sku.status == 'active': sku.status = 'draft'
                        invalidate_approvals(db,sku,user)
                if selection.mode in ('create','update'):
                    food,attrs,doc=values(facts)
                    if food:
                        old=owned_spec(db,sku.id,user['tenant_id'])
                        merged={k:getattr(old,k) for k in SpecInput.model_fields if k!='version'} if old else {}
                        merged.update(food);merged['facts_confirmed']=False;merged['source_note']=food.get('source_note') or selection.reason
                        write_spec(sku.id,SpecInput(version=old.version if old else 0,**merged),user,db,commit=False)
                    for key,value in attrs.items():
                        old=sku_attributes.row(db,user,sku.id,key)
                        sku_attributes.save(db,user,sku.id,key,sku_attributes.Input(version=old.version if old else 0,sku_version=sku.version,value=value,
                            owner_role=sku_attributes.KEYS[key]['owner_role'],source_kind='company_register',source_ref=selection.reason[:200],effective_on=date.today(),idempotency_key=str(uuid4())))
                    if doc:
                        old=db.scalar(select(QualityDocument).where(QualityDocument.tenant_id==user['tenant_id'],QualityDocument.sku_id==sku.id,QualityDocument.number==doc['document_number']))
                        if old:
                            if (old.kind,old.file_ref,old.valid_from.isoformat(),old.valid_until.isoformat())!=(doc['document_kind'],doc['document_url'],doc['document_from'],doc['document_until']):raise HTTPException(409,'Документ с этим номером отличается; измените его в документах качества')
                        else:db.add(QualityDocument(tenant_id=user['tenant_id'],sku_id=sku.id,kind=doc['document_kind'],number=doc['document_number'],file_ref=doc['document_url'],valid_from=date.fromisoformat(doc['document_from']),valid_until=date.fromisoformat(doc['document_until'])))
                suggested=0
                for proposal in row['links']:
                    conflicts=list(db.scalars(select(ProductLink).where(ProductLink.tenant_id==user['tenant_id'],ProductLink.system==proposal['system'],ProductLink.account==proposal['account_id'])))
                    exact=next((l for l in conflicts if l.sku_id==sku.id and l.external_id==proposal['external_id']),None)
                    if exact:continue
                    if any(l.sku_id==sku.id or l.external_id==proposal['external_id'] for l in conflicts):raise HTTPException(409,'Код площадки уже связан с другим товаром')
                    db.add(ProductLink(tenant_id=user['tenant_id'],sku_id=sku.id,system=proposal['system'],account=proposal['account_id'],external_id=proposal['external_id']));suggested+=1
                db.flush()
                log(db,user,'catalog.xlsx_row_applied',{'sku_id':sku.id,'row':selection.row,'mode':selection.mode,'source':selection.reason})
            targets.add(sku.id)
            result[{'create':'created','update':'updated','existing':'existing'}[selection.mode]]+=1
            result['suggested']+=suggested
            result['rows'].append({'row':selection.row,'sku_id':sku.id,'mode':selection.mode,'status':'success'})
        except (HTTPException,ValidationError,IntegrityError,ValueError) as error:
            result['failed']+=1
            result['rows'].append({'row':selection.row,'status':'error','message':str(error.detail) if isinstance(error,HTTPException) else 'Проверьте значения, уникальность артикула и штрихкода' if isinstance(error,IntegrityError) else str(error)})
    db.add(ImportBatch(tenant_id=user['tenant_id'],stream=STREAM,source_key=body.idempotency_key,payload_hash=request_hash,payload={'result':result},row_count=len(body.selections)))
    db.commit()
    return {**result,'unchanged':False}
