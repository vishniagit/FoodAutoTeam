"""Explicit manual RACI evidence, never task routing or process acceptance."""
from ..security import effective_roles
import hashlib
import json
import re
from fastapi import HTTPException
from sqlalchemy import LargeBinary,String,case,cast,func,select,update
from ..models import now
from ..process_map_models import ProcessMap,ProcessMapVersion
from ..raci_models import ProcessRACIRevision as Revision
from ..security import permissions,ROLES

MAX_BYTES=2097152
MAX_NODES=500
TASK_KINDS={'task','userTask','manualTask','serviceTask','businessRuleTask','sendTask','receiveTask','scriptTask','callActivity'}
META=('id','map_id','map_version_id','map_number','revision','actor','created_at','effective_on','source_note','source_hash','snapshot_hash','state')


def encoded(value):
    try:return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False).encode('utf-8')
    except (TypeError,ValueError,UnicodeError):raise HTTPException(422,'Некорректный источник RACI') from None


def digest(value):return hashlib.sha256(encoded(value)).hexdigest()


def text(value,maximum,minimum=1):
    return isinstance(value,str) and minimum<=len(value)<=maximum and value==value.strip() and not any(ord(c)<32 for c in value)


def byte_length(db,column):
    value=cast(column,String)
    return func.octet_length(value) if db.get_bind().dialect.name=='postgresql' else func.length(cast(value,LargeBinary))


def source(db,user,map_id,number,lock=False):
    parent_query=select(ProcessMap.id,ProcessMap.version,ProcessMap.current_version).where(ProcessMap.id==map_id,ProcessMap.tenant_id==user['tenant_id'])
    if lock:parent_query=parent_query.with_for_update()
    parent=db.execute(parent_query).mappings().first()
    if parent is None:raise HTTPException(404,'Карта процесса не найдена')
    fields=('normalized','lane_roles','mappings')
    total=sum(byte_length(db,getattr(ProcessMapVersion,key)) for key in fields)
    columns=[case((func.length(ProcessMapVersion.id)<=100,ProcessMapVersion.id),else_=None).label('id'),ProcessMapVersion.number,ProcessMapVersion.source_sha256]
    columns.extend(case((total<=MAX_BYTES,getattr(ProcessMapVersion,key)),else_=None).label(key) for key in fields)
    row=db.execute(select(*columns).where(ProcessMapVersion.tenant_id==user['tenant_id'],ProcessMapVersion.map_id==map_id,ProcessMapVersion.number==number)).mappings().first()
    if row is None:raise HTTPException(404,'Версия карты процесса не найдена')
    if not text(row['id'],100) or type(parent['version']) is not int or parent['version']<1 or type(parent['current_version']) is not int or parent['current_version']<1:
        raise HTTPException(422,'Некорректные ссылки сохранённой карты')
    raw={key:row[key] for key in fields}
    if any(raw[key] is None for key in fields) or len(encoded(raw))>MAX_BYTES:raise HTTPException(422,'Источник RACI превышает 2 МиБ')
    normalized=raw['normalized']
    if not isinstance(normalized,dict) or not isinstance(normalized.get('nodes'),list) or len(normalized['nodes'])>MAX_NODES:
        raise HTTPException(422,'Для RACI требуется не более 500 узлов')
    if not isinstance(row['source_sha256'],str) or not re.fullmatch('[a-f0-9]{64}',row['source_sha256']):raise HTTPException(422,'Некорректный зарегистрированный SHA источника')
    nodes=[];identities=set()
    for node in normalized['nodes']:
        if not isinstance(node,dict) or any(not text(node.get(key),120 if key!='name' else 200,0 if key=='name' else 1) for key in ('id','name','kind','process_id','scope_id')):
            raise HTTPException(422,'Некорректный узел сохранённой карты')
        if node['id'] in identities:raise HTTPException(422,'Повторяющийся узел карты')
        identities.add(node['id']);nodes.append({**{key:node[key] for key in ('id','name','kind','process_id','scope_id')},'requires_assignment':node['kind'] in TASK_KINDS})
    latest=db.scalar(select(func.max(Revision.revision)).where(Revision.tenant_id==user['tenant_id'],Revision.map_version_id==row['id'])) or 0
    return {'map_id':map_id,'map_version_id':row['id'],'map_number':row['number'],'map_head_version':parent['version'],
        'current_map_number':parent['current_version'],'current_sources':parent['current_version']==number,
        'source_hash':digest({'version_id':row['id'],'number':number,'registered_xml_sha256':row['source_sha256'],**raw}),
        'registered_xml_sha256':row['source_sha256'],'nodes':sorted(nodes,key=lambda n:n['id']),'raci_revision':latest,
        'scope':'all_normalized_nodes','completeness_scope':'task_nodes','company_accepted':False,'routing_changed':False,
        'source_basis':'immutable_map_structural_snapshot_and_registered_xml_digest_not_xml_rehash'}


def matrix(nodes,assignments):
    supplied={}
    for entry in assignments:
        if not isinstance(entry,dict) or set(entry)!={'node_id','R','A','C','I'} or not text(entry['node_id'],120):raise HTTPException(422,'Некорректное явное назначение RACI')
        if entry['node_id'] in supplied:raise HTTPException(422,'Повторяющееся назначение узла')
        for key in ('R','C','I'):
            roles=entry[key]
            if not isinstance(roles,list) or len(roles)>len(ROLES) or any(not isinstance(role,str) or role not in ROLES for role in roles) or len(set(roles))!=len(roles):raise HTTPException(422,'Назначения содержат неизвестные или повторяющиеся роли')
        if entry['A'] is not None and (not isinstance(entry['A'],str) or entry['A'] not in ROLES):raise HTTPException(422,'Для узла допускается одна роль A')
        supplied[entry['node_id']]={key:sorted(entry[key]) if key!='A' else entry[key] for key in ('R','A','C','I')}
    if set(supplied)-{node['id'] for node in nodes}:raise HTTPException(422,'Назначение ссылается на неизвестный узел')
    result=[]
    for node in nodes:
        roles=supplied.get(node['id'],{'R':[],'A':None,'C':[],'I':[]})
        missing=[]
        if node['requires_assignment'] and not roles['R']:missing.append('responsible_missing')
        if node['requires_assignment'] and roles['A'] is None:missing.append('accountable_missing')
        result.append({'node':node,'roles':roles,'complete':not missing,'missing':missing})
    return result


def record(db,user,map_id,number,body):
    granted=permissions(user)
    if not {'tasks.read','automation.write'}<=granted or not effective_roles(user)&{'head','admin'}:raise HTTPException(403,'RACI изменяет руководитель или администратор с доступом к автоматизации')
    if not text(user['id'],1024):raise HTTPException(422,'Некорректный автор RACI')
    if not text(body['source_note'],2000,3) or not text(body['idempotency_key'],100,3):raise HTTPException(422,'Укажите явное описание источника и ключ записи')
    if db.get_bind().dialect.name=='sqlite':db.execute(update(ProcessMap).where(False).values(version=ProcessMap.version))
    current=source(db,user,map_id,number,lock=True)
    _,assignment_state=latest_assignment(db,user['tenant_id'],current)
    if assignment_state=='invalid_or_capped':raise HTTPException(409,'Последний снимок RACI повреждён или превышает предел; нужна отдельная проверка источника')
    fingerprint=digest(body)
    existing=db.scalar(select(Revision).where(Revision.tenant_id==user['tenant_id'],Revision.map_version_id==current['map_version_id'],Revision.idempotency_key==body['idempotency_key']))
    if existing:
        if existing.payload_hash!=fingerprint:raise HTTPException(409,'Ключ RACI уже использован для других назначений')
        return existing,True
    if not current['current_sources'] or current['map_head_version']!=body['map_head_version'] or current['source_hash']!=body['source_hash'] or current['raci_revision']!=body['revision']:
        raise HTTPException(409,'Карта или назначения изменились; обновите исходный снимок')
    entries=matrix(current['nodes'],body['assignments'])
    complete=any(entry['node']['requires_assignment'] for entry in entries) and all(entry['complete'] for entry in entries)
    snapshot={'source':{key:current[key] for key in ('map_id','map_version_id','map_number','registered_xml_sha256','source_hash','source_basis','scope')},
        'effective_on':body['effective_on'],'source_note':body['source_note'],'entries':entries,'state':'complete' if complete else 'incomplete',
        'company_accepted':False,'routing_changed':False,'completeness_basis':'explicit_R_and_one_A_for_task_nodes_non_task_nodes_not_required_not_company_acceptance'}
    if len(encoded(snapshot))>MAX_BYTES or len(json.dumps(snapshot,ensure_ascii=True).encode())>MAX_BYTES:raise HTTPException(422,'Снимок RACI превышает 2 МиБ')
    from datetime import date
    row=Revision(tenant_id=user['tenant_id'],map_id=map_id,map_version_id=current['map_version_id'],map_number=number,
        revision=body['revision']+1,actor=user['id'],created_at=now(),effective_on=date.fromisoformat(body['effective_on']),source_note=body['source_note'],
        source_hash=current['source_hash'],snapshot_hash=digest(snapshot),payload_hash=fingerprint,idempotency_key=body['idempotency_key'],state=snapshot['state'],snapshot=snapshot)
    db.add(row);db.flush();return row,False


def metadata(row,current):
    from .pagination import utc
    result={key:getattr(row,key) for key in META}
    result.update(created_at=utc(row.created_at).isoformat(),effective_on=row.effective_on.isoformat(),current_sources=current['current_sources'] and current['source_hash']==row.source_hash,
        assignment_state='latest' if row.revision==current['raci_revision'] else 'historical',request_hash=row.payload_hash,company_accepted=False,routing_changed=False)
    return result


def latest_assignment(db,tenant,current):
    if current['raci_revision']==0:return None,'not_recorded'
    latest=db.scalar(select(Revision).where(Revision.tenant_id==tenant,Revision.map_version_id==current['map_version_id'],
        Revision.revision==current['raci_revision'],byte_length(db,Revision.snapshot)<=MAX_BYTES))
    if latest is None or not valid_snapshot(latest) or latest.source_hash!=current['source_hash']:return None,'invalid_or_capped'
    return latest,'available'


def valid_snapshot(row):
    value=row.snapshot
    if not text(row.source_note,2000,3):return False
    if not isinstance(value,dict) or set(value)!={'source','effective_on','source_note','entries','state','company_accepted','routing_changed','completeness_basis'}:return False
    if value['company_accepted'] is not False or value['routing_changed'] is not False or value['effective_on']!=row.effective_on.isoformat() or value['source_note']!=row.source_note or value['state']!=row.state:return False
    source=value['source'];entries=value['entries']
    if not isinstance(source,dict) or set(source)!={'map_id','map_version_id','map_number','registered_xml_sha256','source_hash','source_basis','scope'}:return False
    if source['map_id']!=row.map_id or source['map_version_id']!=row.map_version_id or type(source['map_number']) is not int or source['map_number']!=row.map_number or source['source_hash']!=row.source_hash:return False
    if source['scope']!='all_normalized_nodes' or source['source_basis']!='immutable_map_structural_snapshot_and_registered_xml_digest_not_xml_rehash':return False
    if not isinstance(source['registered_xml_sha256'],str) or not re.fullmatch('[a-f0-9]{64}',source['registered_xml_sha256']):return False
    if not isinstance(entries,list) or len(entries)>MAX_NODES:return False
    nodes=[];assignments=[]
    for entry in entries:
        if not isinstance(entry,dict) or set(entry)!={'node','roles','complete','missing'}:return False
        if type(entry['complete']) is not bool:return False
        node=entry['node'];roles=entry['roles']
        if not isinstance(node,dict) or set(node)!={'id','name','kind','process_id','scope_id','requires_assignment'} or any(not text(node[key],200 if key=='name' else 120,0 if key=='name' else 1) for key in ('id','name','kind','process_id','scope_id')):return False
        if type(node['requires_assignment']) is not bool or node['requires_assignment']!=(node['kind'] in TASK_KINDS):return False
        if not isinstance(roles,dict) or set(roles)!={'R','A','C','I'}:return False
        nodes.append(node);assignments.append({'node_id':node['id'],**roles})
    if len({node['id'] for node in nodes})!=len(nodes):return False
    try:
        reconstructed=matrix(nodes,assignments)
        state='complete' if any(entry['node']['requires_assignment'] for entry in reconstructed) and all(entry['complete'] for entry in reconstructed) else 'incomplete'
        return reconstructed==entries and value['state']==state and value['completeness_basis']=='explicit_R_and_one_A_for_task_nodes_non_task_nodes_not_required_not_company_acceptance' and digest(value)==row.snapshot_hash and len(encoded(value))<=MAX_BYTES
    except HTTPException:return False
