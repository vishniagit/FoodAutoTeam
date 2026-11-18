from ..security import effective_roles
from .task_transitions import change_status
"""Record explicit current XLSX previews; never auto-import or infer absent accounts."""
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select

from ..defect_models import DataDefect, DataDefectDecision
from ..models import Task
from ..security import ROLES, permissions
from ..workspace_models import Employee
from ..domains.sku_matrix import preview_data
from .sku_matrix import digest
from .operations import claim, emit, exception_task, owned
from .task_access import assignee, can_work
from .audit import log

KINDS={
    'missing_code':'Пустой явно заданный артикул', 'multiple_external_for_code':'Артикул связан с несколькими ID одного кабинета 1С',
    'numeric_identifier':'Числовой идентификатор', 'invalid_ean':'Некорректный EAN',
    'duplicate_code':'Повтор артикула в матрице', 'duplicate_external':'Повтор внешнего ID в матрице',
    'missing_configured_link':'Нет ID явно назначенного кабинета', 'link_conflict':'Конфликт существующей связи',
    'unmatched_row':'Нет кандидата сопоставления', 'ambiguous_match':'Несколько кандидатов',
    'manual_match_required':'Нужна проверка подсказки по названию', 'invalid_new_product':'Неполные поля нового товара'}
SOURCE='import_defect'


def validate_owner(db,user,role,employee_id):
    if role not in ROLES or role=='viewer':raise HTTPException(422,'Выберите рабочую роль')
    team='team.write' in permissions(user)
    if not team and role not in effective_roles(user):raise HTTPException(403,'Назначение другой роли требует права управления командой')
    if employee_id:
        employee=assignee(db,employee_id,role,user['tenant_id'])
        if not team and employee.subject!=user['id']:raise HTTPException(403,'Назначение другого сотрудника требует права управления командой')
    return role,employee_id


def decision(db,user,row,action,reason,from_status=None):
    db.add(DataDefectDecision(id=str(uuid4()),tenant_id=user['tenant_id'],defect_id=row.id,version=row.version,
        action=action,from_status=from_status,to_status=row.status,owner_role=row.owner_role,
        assignee_id=row.assignee_id,reason=reason,actor=user['id']))
    log(db,user,'import_defect.'+action,{'defect_id':row.id,'version':row.version,'kind':row.kind,
        'status':row.status,'owner_role':row.owner_role,'assignee_id':row.assignee_id})
    emit(db,user['tenant_id'],'import_defect.'+action,{'defect_id':row.id,'version':row.version,'task_id':row.task_id})


def issues(records,body,skus):
    known={sku.id for sku in skus}; result=[]
    external_by_code={}
    for row in records:
        code=row['facts'].get('code','').strip().upper()
        if code:
            for link in row['links']:
                if link['system']=='onec':
                    external_by_code.setdefault((code,link['account_id']),set()).add(link['external_id'])
    for row in records:
        grouped={}
        def add(kind,field=None,system=None):
            details=grouped.setdefault(kind,{'fields':set(),'systems':set()})
            if field:details['fields'].add(field)
            if system:details['systems'].add(system)
        code=row['facts'].get('code','').strip().upper()
        if 'code' in body.mapping and not code:add('missing_code','code')
        if code and any(column.system=='onec' and len(external_by_code.get((code,column.account_id),set()))>1 for column in body.links):
            add('multiple_external_for_code','code','onec')
        for issue in row['defects']:
            kind=issue['code']
            if kind not in KINDS:raise HTTPException(422,'Неизвестный тип дефекта предпросмотра')
            # External header names may contain arbitrary private text: store only systems.
            field=issue.get('field')
            if field in body.mapping:add(kind,field)
            else:
                systems=[column.system for column in body.links if column.column==field]
                for system in systems:add(kind,system=system)
                if not systems:add(kind)
        candidates=row['candidates']
        if not candidates:add('unmatched_row')
        elif len(candidates)>1:add('ambiguous_match')
        elif not set(candidates[0]['reasons'])&{'exact_ean','exact_internal_code'}:add('manual_match_required')
        exact={candidate['sku_id'] for candidate in candidates if set(candidate['reasons'])&{'exact_ean','exact_internal_code'}}
        for column in body.links:
            links=[link for link in row['links'] if link['system']==column.system and link['account_id']==column.account_id]
            if not links:add('missing_configured_link',system=column.system)
            for link in links:
                target=link['existing_sku_id']
                if target is not None and target not in known:raise HTTPException(422,'Существующая связь ссылается вне доступного справочника')
                if target and exact and target not in exact:add('link_conflict',system=column.system)
        # Missing new-product economics are defects only when no current candidate exists.
        if not candidates:
            for error in row['new_product_errors']:
                field=error['field'].split('.')[0]
                add('invalid_new_product',field=field if field in {'code','name','category','brand','ean','price','cost','stock'} else 'product')
        for kind,details in sorted(grouped.items()):
            result.append({'row_number':row['row'],'kind':kind,'details':{
                'fields':sorted(details['fields']),'systems':sorted(details['systems']),
                'candidate_count':len(candidates)}})
    if len(result)>500:raise HTTPException(422,'Максимум 500 дефектов за регистрацию; уменьшите матрицу')
    return result


def record_preview(db,user,body):
    # Parser and all source/assignment validations precede persisted effects.
    parsed,records,skus,_,catalog_hash=preview_data(db,user,body,lock=True)
    if parsed['source_sha256']!=body.source_sha256 or catalog_hash!=body.catalog_hash:
        raise HTTPException(409,'Источник или справочник изменился; повторите предпросмотр')
    owner,employee=validate_owner(db,user,body.owner_role,body.assignee_id)
    config_hash=digest({'sheet_name':body.sheet_name,'header_row':body.header_row,'mapping':body.mapping,
        'links':[column.model_dump() for column in body.links]})
    planned=issues(records,body,skus)
    created=existing=0;identities=[]
    for issue in planned:
        fingerprint=digest({'tenant':user['tenant_id'],'source':parsed['source_sha256'],'config':config_hash,
            'row':issue['row_number'],'kind':issue['kind']})
        row=db.scalar(select(DataDefect).where(DataDefect.tenant_id==user['tenant_id'],DataDefect.fingerprint==fingerprint).with_for_update())
        if row:
            existing+=1;identities.append(row.id);continue
        row=DataDefect(id=str(uuid4()),tenant_id=user['tenant_id'],fingerprint=fingerprint,
            source_sha256=parsed['source_sha256'],config_hash=config_hash,catalog_hash=catalog_hash,
            **issue,owner_role=owner,assignee_id=employee,task_id=str(uuid4()),version=1,status='open')
        db.add(row);db.flush()
        task=exception_task(db,user['tenant_id'],SOURCE,row.id,'Дефект XLSX: '+KINDS[row.kind]+' · строка '+str(row.row_number),owner)
        # One task for this permanent defect identity; closed defects are never re-created.
        task.assignee_id=employee
        db.flush()
        row.task_id=task.id
        decision(db,user,row,'created','Явная регистрация проверенного предпросмотра')
        db.flush();created+=1;identities.append(row.id)
    return {'created':created,'existing':existing,'record_count':len(planned),'defect_ids':identities,
        'source_sha256':parsed['source_sha256'],'config_hash':config_hash,'catalog_hash':catalog_hash,
        'external_actions':False,'raw_file_stored':False}


def task_for_write(db,user,row):
    task=owned(db,Task,row.task_id,user['tenant_id'])
    if not can_work(db,task,user):raise HTTPException(403,'Дефект назначен другой роли или сотруднику')
    return task


def decide(db,user,identity,body):
    row=owned(db,DataDefect,identity,user['tenant_id'])
    if row.status!='open':raise HTTPException(409,'Дефект уже закрыт; повторная регистрация его не открывает')
    task=task_for_write(db,user,row)
    if body.status=='resolved' and task.status=='waiting' and 'tasks.approve' not in permissions(user):
        raise HTTPException(403,'Завершение ожидающей согласования задачи доступно руководителю')
    if task.status in {'done','cancelled'}:
        claim(db,task,task.version)
    else:
        change_status(db,task,task.version,'done' if body.status=='resolved' else 'cancelled',mode='domain_condition',source_kind='import_defect.'+body.status,actor=user.get('id') or None)
    claim(db,row,body.version)
    previous=row.status;row.status=body.status
    # Generic task assignment/deactivation can change the live assignee independently.
    row.owner_role=task.role;row.assignee_id=task.assignee_id
    decision(db,user,row,'decided',body.reason,previous)
    db.flush();return row


def assign(db,user,identity,body):
    # Employee -> task lock order matches generic assignment and deactivation.
    role,employee=validate_owner(db,user,body.owner_role,body.assignee_id)
    row=owned(db,DataDefect,identity,user['tenant_id'])
    if row.status!='open':raise HTTPException(409,'Назначения закрытого дефекта сохраняются в истории')
    task=task_for_write(db,user,row)
    if task.status in {'done','cancelled'}:raise HTTPException(409,'Закрытая задача не переназначается; примите решение по дефекту')
    claim(db,task,task.version)
    claim(db,row,body.version)
    row.owner_role=role;row.assignee_id=employee
    task.role=role;task.assignee_id=employee
    decision(db,user,row,'assigned',body.reason,row.status)
    db.flush();return row


def present_many(db,user,records):
    task_ids={row.task_id for row in records}
    tasks={row.id:row for row in db.scalars(select(Task).where(Task.tenant_id==user['tenant_id'],Task.id.in_(task_ids)))} if task_ids else {}
    employee_ids={task.assignee_id for task in tasks.values() if task.assignee_id}
    employees={row.id:row for row in db.scalars(select(Employee).where(Employee.tenant_id==user['tenant_id'],Employee.id.in_(employee_ids)))} if employee_ids else {}
    allowed='catalog.write' in permissions(user);result=[]
    for row in records:
        item={key:getattr(row,key) for key in ('id','version','fingerprint','source_sha256','config_hash','catalog_hash','row_number','kind','details','status','owner_role','assignee_id','task_id','created_at','updated_at')}
        task=tasks.get(row.task_id)
        can=bool(allowed and row.status=='open' and task and can_work(db,task,user,employee=employees.get(task.assignee_id)))
        item.update(can_decide=can,can_assign=bool(can and task.status not in {'done','cancelled'}),kind_title=KINDS.get(row.kind,row.kind))
        if task:
            item.update(owner_role=task.role,assignee_id=task.assignee_id,task_version=task.version,task_status=task.status)
        result.append(item)
    return result
