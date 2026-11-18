"""Transactional append-only design evidence. No commits, restores or image writes."""
from ..security import effective_roles
from datetime import datetime
import hashlib
import json
import re
from urllib.parse import quote
from fastapi import HTTPException
from sqlalchemy import String, case, cast, func, select
from ..design_revision_models import DesignProjectRevision as Revision
from ..models import SKU, now
from ..workspace_models import BrandPreset, DesignAsset, DesignProject
from ..security import permissions
from .pagination import utc

MAX_SNAPSHOT_BYTES=65536
ACTIONS={'observed_current','created','edited','submitted','approved','rejected'}
REASONS={'sku_missing_or_invalid','composition_missing_or_invalid','frozen_preset_missing_or_invalid',
    'source_asset_missing_or_invalid','render_asset_missing_or_invalid','project_text_missing_or_invalid','approval_actor_source_invalid'}
META=('id','project_id','project_version','action','actor','event_at','captured_at','source_state','source_reasons','snapshot_hash','previous_hash','chain_hash')
HASH=re.compile(r'^[a-f0-9]{64}$')
COLOR=re.compile(r'^#[a-fA-F0-9]{6}$')


def canonical(value):
    try:return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
    except (ValueError,TypeError,UnicodeError):raise HTTPException(422,'Некорректный источник истории дизайна') from None


def bounded(value):
    encoded=canonical(value)
    # Covers default SQLAlchemy JSON serialization too; JSON is never raw PNG.
    stored=json.dumps(value,ensure_ascii=True,allow_nan=False).encode('utf-8')
    if len(encoded)>MAX_SNAPSHOT_BYTES or len(stored)>MAX_SNAPSHOT_BYTES:
        raise HTTPException(422,'Снимок дизайна превышает 64 КиБ')
    return encoded


def text(value,limit,minimum=0):
    return isinstance(value,str) and minimum<=len(value)<=limit and not any(ord(c)<32 and c not in '\n\r\t' for c in value)


def version(value):
    return type(value) is int and value>0


def safe_string(column,limit):
    return case((func.length(column)<=limit,column),else_=None)


def asset(db,tenant,identity,sku_id):
    fields=('id','sku_id','kind','width','height','sha256')
    row=db.execute(select(*(getattr(DesignAsset,key) for key in fields),safe_string(DesignAsset.name,200).label('name'),
        safe_string(DesignAsset.rights,2000).label('rights')).where(DesignAsset.tenant_id==tenant,DesignAsset.id==identity,
            DesignAsset.sku_id==sku_id)).mappings().first()
    if row is None:return None
    valid=(text(row['id'],100,1) and row['kind'] in ('source','render') and text(row['name'],200,2)
        and text(row['rights'],2000,3) and type(row['width']) is int and type(row['height']) is int
        and 32<=row['width']<=4096 and 32<=row['height']<=4096 and row['width']*row['height']<=4000000
        and isinstance(row['sha256'],str) and HASH.fullmatch(row['sha256']))
    return dict(row) if valid else None


def snapshot(db,row,action,comment='',approval_execution=None):
    reasons=[]
    product=db.execute(select(SKU.id,safe_string(SKU.code,1000).label('code'),safe_string(SKU.name,1000).label('name'),
        SKU.version,SKU.status).where(SKU.tenant_id==row.tenant_id,SKU.id==row.sku_id)).mappings().first()
    if product is None or not text(product['code'],1000,1) or not text(product['name'],1000,1) or not version(product['version']):
        product=None;reasons.append('sku_missing_or_invalid')
    settings=row.settings if isinstance(row.settings,dict) else {}
    composition=settings.get('composition')
    if not (isinstance(composition,dict) and text(composition.get('headline'),120,1)
        and text(composition.get('caption'),240) and composition.get('layout') in ('portrait','square')):
        composition=None;reasons.append('composition_missing_or_invalid')
    else:composition={key:composition[key] for key in ('headline','caption','layout')}
    preset=settings.get('preset')
    valid_preset=(isinstance(preset,dict) and preset.get('id')==row.preset_id and text(preset.get('name'),200,2)
        and all(isinstance(preset.get(key),str) and COLOR.fullmatch(preset[key]) for key in ('background','accent','text_color'))
        and preset.get('font') in ('Arial','Georgia') and version(preset.get('version')))
    if not valid_preset or db.scalar(select(BrandPreset.id).where(BrandPreset.tenant_id==row.tenant_id,BrandPreset.id==row.preset_id)) is None:
        preset=None;reasons.append('frozen_preset_missing_or_invalid')
    else:preset={key:preset[key] for key in ('id','name','background','accent','text_color','font','version')}
    source=asset(db,row.tenant_id,row.source_asset_id,row.sku_id)
    render=asset(db,row.tenant_id,row.result_asset_id,row.sku_id)
    if source is None:reasons.append('source_asset_missing_or_invalid')
    if render is None or render['kind']!='render':render=None;reasons.append('render_asset_missing_or_invalid')
    title=row.title if text(row.title,200,3) else None
    brief=row.brief if text(row.brief,4000) else None
    if title is None or brief is None:reasons.append('project_text_missing_or_invalid')
    approved_by=row.approved_by if row.approved_by is None or text(row.approved_by,1024,1) else None
    if row.approved_by is not None and approved_by is None:reasons.append('approval_actor_source_invalid')
    execution=None
    if approval_execution is not None:
        from ..approval_policy_models import ApprovalExecution
        proof=db.execute(select(ApprovalExecution.id,ApprovalExecution.approval_id,ApprovalExecution.object_version,ApprovalExecution.action).where(
            ApprovalExecution.tenant_id==row.tenant_id,ApprovalExecution.id==approval_execution.id,
            ApprovalExecution.object_type=='design_project',ApprovalExecution.object_id==row.id,
            ApprovalExecution.object_version==row.version-1,ApprovalExecution.action=='approve',ApprovalExecution.actor==row.approved_by)).mappings().first()
        if proof is None or action!='approved':raise HTTPException(409,'Доказательство согласования не относится к этой версии дизайна')
        execution=dict(proof)
    value={'project':{'id':row.id,'version':row.version,'title':title,'brief':brief,'source_updated_at':utc(row.updated_at).isoformat()},
        'sku':dict(product) if product is not None else None,'composition':composition,'preset':preset,
        'source_asset':source,'render_asset':render,'workflow':{'status':row.status,'approved_by':approved_by,
            'approval_binding_state':'execution_linked' if execution else 'not_recorded','approval_execution':execution},
        'transition':{'action':action,'comment':comment}}
    if 'editor' in settings:
        from ..domains.platform_v3.editor_schemas import EditorDocument
        value['editor'] = EditorDocument.model_validate(settings['editor']).model_dump()
    bounded(value)
    return value,'insufficient_sources' if reasons else 'available',reasons


def chain_payload(row):
    return {'tenant_id':row.tenant_id,'project_id':row.project_id,'project_version':row.project_version,'action':row.action,
        'actor':row.actor,'event_at':utc(row.event_at).isoformat() if row.event_at else None,
        'captured_at':utc(row.captured_at).isoformat(),'source_state':row.source_state,'source_reasons':row.source_reasons,
        'snapshot_hash':row.snapshot_hash,'previous_hash':row.previous_hash}


def chain_hash(row):
    return hashlib.sha256(canonical(chain_payload(row))).hexdigest()


def latest(db,row):
    return db.scalar(select(Revision).where(Revision.tenant_id==row.tenant_id,Revision.project_id==row.id)
        .order_by(Revision.project_version.desc()).limit(1))


def append(db,row,action,user=None,comment='',approval_execution=None):
    if action not in ACTIONS or not version(row.version) or not text(row.id,100,1) or not text(row.tenant_id,100,1):
        raise HTTPException(422,'Некорректная версия дизайнерского проекта')
    if row.status not in ('draft','review','approved','rejected'):raise HTTPException(422,'Неизвестный этап дизайна')
    if not text(comment,2000):raise HTTPException(422,'Комментарий истории превышает допустимые границы')
    if db.scalar(select(DesignProject.id).where(DesignProject.id==row.id,DesignProject.tenant_id==row.tenant_id)) is None:
        raise HTTPException(404,'Дизайнерский проект не найден')
    if action!='observed_current':
        if user is None or user['tenant_id']!=row.tenant_id:raise HTTPException(404,'Дизайнерский проект не найден')
        if 'design.write' not in permissions(user):raise HTTPException(403,'Нет доступа к изменению дизайна')
        if not text(user['id'],1024,1):raise HTTPException(422,'Некорректный автор изменения')
        if action in ('approved','rejected') and not effective_roles(user) & {'product_manager','head','admin'}:
            raise HTTPException(403,'Макет утверждает продакт-менеджер')
    db.flush()
    previous=latest(db,row)
    if previous is not None and integrity(db,previous)!='verified':raise HTTPException(409,'Предшествующая версия истории повреждена')
    value,state,reasons=snapshot(db,row,action,comment,approval_execution)
    digest=hashlib.sha256(bounded(value)).hexdigest()
    if previous and previous.project_version==row.version:
        if previous.snapshot_hash==digest and previous.action==action and previous.actor==(user['id'] if user and action!='observed_current' else None):return previous
        raise HTTPException(409,'Эта версия дизайна уже зафиксирована с другими данными')
    if action=='observed_current' and previous is not None:raise HTTPException(409,'История текущей версии дизайна имеет разрыв')
    if action!='observed_current':
        if previous is None and not (action=='created' and row.version==1):raise HTTPException(409,'Сначала зафиксируйте наблюдаемую исходную версию')
        if previous is not None and row.version!=previous.project_version+1:raise HTTPException(409,'Нарушена последовательность версий дизайна')
        expected={'created':'draft','edited':'draft','submitted':'review','approved':'approved','rejected':'rejected'}
        if row.status!=expected[action]:raise HTTPException(409,'Этап не соответствует действию истории')
        if action in ('submitted','approved','rejected') and previous is not None:
            prior=previous.snapshot['workflow']['status']
            if (action=='submitted' and prior not in ('draft','rejected')) or (action in ('approved','rejected') and prior!='review'):
                raise HTTPException(409,'Предшествующий этап не допускает переход')
        if action in ('created','edited') and state!='available':raise HTTPException(422,'Источники нового макета недоступны или повреждены')
        if action=='approved' and row.approved_by!=user['id']:raise HTTPException(409,'Автор утверждения не соответствует переходу')
        if action=='rejected' and not comment.strip():raise HTTPException(422,'Укажите причину возврата')
    captured=now()
    revision=Revision(tenant_id=row.tenant_id,project_id=row.id,project_version=row.version,action=action,
        actor=user['id'] if user and action!='observed_current' else None,event_at=captured if action!='observed_current' else None,
        captured_at=captured,source_state=state,source_reasons=reasons,snapshot=value,snapshot_hash=digest,
        previous_hash=previous.chain_hash if previous else None,chain_hash='0'*64)
    revision.chain_hash=chain_hash(revision)
    db.add(revision);db.flush()
    return revision


def capture_observed_current(db,row):
    previous=latest(db,row)
    if previous and previous.project_version==row.version:return previous
    return append(db,row,'observed_current')


def capture_transition(db,row,user,action,comment='',approval_execution=None):
    return append(db,row,action,user,comment,approval_execution)


def metadata(row):
    getter=(lambda key:row[key]) if hasattr(row,'keys') else (lambda key:getattr(row,key))
    item={key:getter(key) for key in META}
    for key in ('event_at','captured_at'):
        if item[key] is not None:item[key]=utc(item[key]).isoformat()
    item['is_observed_baseline']=item['action']=='observed_current'
    if not isinstance(item['source_reasons'],list) or len(item['source_reasons'])>len(REASONS) or any(not isinstance(reason,str) or reason not in REASONS for reason in item['source_reasons']):
        item['source_reasons']=['revision_metadata_invalid'];item['source_state']='unavailable'
    return item


def snapshot_size(db):
    text=cast(Revision.snapshot,String)
    if db.get_bind().dialect.name=='postgresql':return func.octet_length(text)
    from sqlalchemy import LargeBinary
    return func.length(cast(text,LargeBinary))


def metadata_columns():
    columns=[]
    for key in META:
        column=getattr(Revision,key)
        if key=='actor':column=safe_string(column,1024)
        if key=='source_reasons':column=case((func.length(cast(column,String))<=2048,column),else_=None)
        columns.append(column.label(key))
    return columns


def integrity(db,row):
    try:
        if not valid_snapshot(row) or hashlib.sha256(bounded(row.snapshot)).hexdigest()!=row.snapshot_hash or chain_hash(row)!=row.chain_hash:return 'invalid'
    except HTTPException:return 'invalid'
    if row.previous_hash is None:return 'verified' if row.action=='observed_current' or (row.action=='created' and row.project_version==1) else 'invalid'
    predecessor=db.scalar(select(Revision).where(Revision.tenant_id==row.tenant_id,Revision.project_id==row.project_id,
        Revision.project_version<row.project_version,snapshot_size(db)<=MAX_SNAPSHOT_BYTES).order_by(Revision.project_version.desc()).limit(1))
    if predecessor is None:return 'predecessor_missing'
    try:
        correct=(predecessor.project_version==row.project_version-1 and predecessor.chain_hash==row.previous_hash
            and valid_snapshot(predecessor) and hashlib.sha256(bounded(predecessor.snapshot)).hexdigest()==predecessor.snapshot_hash
            and chain_hash(predecessor)==predecessor.chain_hash)
    except HTTPException:return 'invalid'
    return 'verified' if correct else 'invalid'


def images(db,row):
    result={}
    sku=row.snapshot.get('sku')
    for key,source in (('source','source_asset'),('render','render_asset')):
        frozen=row.snapshot.get(source)
        current=asset(db,row.tenant_id,frozen['id'],sku['id']) if isinstance(frozen,dict) and isinstance(sku,dict) else None
        state='not_captured' if not isinstance(frozen,dict) else 'missing' if current is None else 'metadata_matches' if current==frozen else 'mismatch'
        result[key]={'state':state,'image_url':'/api/design/assets/'+quote(current['id'],safe='')+'/image' if state=='metadata_matches' else None,
            'verification':'tenant_sku_stored_digest_and_dimensions_only_no_blob_rehash'}
    return result


def valid_snapshot(row):
    value=row.snapshot
    keys={'project','sku','composition','preset','source_asset','render_asset','workflow','transition'}
    if not isinstance(value,dict) or set(value) not in (keys,keys|{'editor'}):return False
    if 'editor' in value:
        from pydantic import ValidationError
        from ..domains.platform_v3.editor_schemas import EditorDocument
        try:EditorDocument.model_validate(value['editor'])
        except (ValidationError,TypeError):return False
    expected={'project':{'id','version','title','brief','source_updated_at'},'sku':{'id','code','name','version','status'},
        'composition':{'headline','caption','layout'},'preset':{'id','name','background','accent','text_color','font','version'},
        'source_asset':{'id','sku_id','name','kind','rights','width','height','sha256'},
        'render_asset':{'id','sku_id','name','kind','rights','width','height','sha256'},
        'workflow':{'status','approved_by','approval_binding_state','approval_execution'},'transition':{'action','comment'}}
    for key,fields in expected.items():
        section=value[key]
        if section is None and key in {'sku','composition','preset','source_asset','render_asset'}:continue
        if not isinstance(section,dict) or set(section)!=fields:return False
    project=value['project']
    if project['id']!=row.project_id or not version(project['version']) or project['version']!=row.project_version or not text(project['source_updated_at'],64,1):return False
    try:datetime.fromisoformat(project['source_updated_at'])
    except ValueError:return False
    if project['title'] is not None and not text(project['title'],200,3):return False
    if project['brief'] is not None and not text(project['brief'],4000):return False
    sku=value['sku'];composition=value['composition'];preset=value['preset']
    if sku is not None and not (text(sku['id'],100,1) and text(sku['code'],1000,1) and text(sku['name'],1000,1) and version(sku['version']) and sku['status'] in ('active','draft','archived')):return False
    if composition is not None and not (text(composition['headline'],120,1) and text(composition['caption'],240) and composition['layout'] in ('portrait','square')):return False
    if preset is not None and not (text(preset['id'],100,1) and text(preset['name'],200,2) and version(preset['version']) and preset['font'] in ('Arial','Georgia') and all(isinstance(preset[key],str) and COLOR.fullmatch(preset[key]) for key in ('background','accent','text_color'))):return False
    for key in ('source_asset','render_asset'):
        item=value[key]
        if item is None:continue
        if not (text(item['id'],100,1) and text(item['sku_id'],100,1) and text(item['name'],200,2) and text(item['rights'],2000,3) and item['kind'] in ('source','render') and type(item['width']) is int and type(item['height']) is int and 32<=item['width']<=4096 and 32<=item['height']<=4096 and item['width']*item['height']<=4000000 and isinstance(item['sha256'],str) and HASH.fullmatch(item['sha256'])):return False
        if sku is not None and item['sku_id']!=sku['id']:return False
        if key=='render_asset' and item['kind']!='render':return False
    workflow=value['workflow'];transition=value['transition']
    if workflow['status'] not in ('draft','review','approved','rejected') or workflow['approval_binding_state'] not in ('not_recorded','execution_linked'):return False
    if workflow['approved_by'] is not None and not text(workflow['approved_by'],1024,1):return False
    proof=workflow['approval_execution']
    if proof is not None and (not isinstance(proof,dict) or set(proof)!={'id','approval_id','object_version','action'}
        or not text(proof['id'],100,1) or not text(proof['approval_id'],100,1) or not version(proof['object_version']) or proof['object_version']!=row.project_version-1 or proof['action']!='approve'):return False
    if (workflow['approval_binding_state']=='execution_linked')!=(proof is not None):return False
    if transition['action']!=row.action or not text(transition['comment'],2000):return False
    if not isinstance(row.source_reasons,list) or len(row.source_reasons)>len(REASONS) or any(not isinstance(reason,str) or reason not in REASONS for reason in row.source_reasons):return False
    if row.source_state not in ('available','insufficient_sources'):return False
    if bool(row.source_reasons)!=(row.source_state=='insufficient_sources') or len(set(row.source_reasons))!=len(row.source_reasons):return False
    if row.source_state=='available' and any(value[key] is None for key in ('sku','composition','preset','source_asset','render_asset')):return False
    return True
