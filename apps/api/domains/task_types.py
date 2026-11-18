"""Internal typed templates. Manual copies never inherit automatic lifecycle hooks."""
from ..security import effective_roles
from datetime import timedelta
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from ..models import Task, now
from ..security import require, db_session
from ..services.task_access import assignee, can_work
from ..services.operations import owned, claim
from ..services.audit import log
from ..services.task_transitions import record_created

router = APIRouter(prefix='/task-types', tags=['task-types'])
# Calendar defaults are local starting points requiring team validation, not approved BPMN SLA.
SPECS = [
 ('sku_link_missing','Подтвердить связь SKU','marketplace_manager',2,'Сверить идентификаторы|Подтвердить соответствие товара','Соответствующая обязательная связь подтверждена',True,'04'),
 ('sku_onec_card_missing','Подготовить карточку 1С','product_manager',2,'Проверить реквизиты товара|Передать карточку на проверку','Карточка 1С подтверждена',False,'04'),
 ('ean_duplicate','Разобрать дубликат EAN','product_manager',1,'Найти совпадающие товары|Проверить штрихкод оригинала','Дублирующий код исправлен',False,'04'),
 ('idea_committee_review','Рассмотреть продуктовую идею','head',3,'Изучить обоснование|Зафиксировать решение комитета','Решение по идее принято',True,'16'),
 ('rfq_followup','Получить ответ на запрос предложения','buyer',2,'Проверить условия запроса|Зафиксировать ответ поставщика','Предложение поставщика зарегистрировано',False,'14'),
 ('sample_evaluation','Оценить образец поставщика','product_manager',3,'Проверить упаковку|Оценить качество|Зафиксировать заключение','Заключение по образцу принято',False,'14'),
 ('contract_review','Проверить договор поставщика','buyer',3,'Проверить реквизиты|Сверить условия оплаты и поставки','Договор согласован',False,'14'),
 ('purchase_order_approve','Согласовать заказ поставщику','head',1,'Сверить ассортимент|Проверить сумму и условия','Заказ утверждён или отменён',True,'13'),
 ('supply_delayed','Разобрать задержку поставки','buyer',1,'Уточнить статус|Зафиксировать новую дату','Заказ закрыт или поставка завершена',True,'13'),
 ('quality_claim','Подготовить претензию по качеству','buyer',2,'Зафиксировать расхождения|Приложить доказательства|Согласовать решение','Претензия урегулирована',False,'13'),
 ('mp_acceptance_mismatch','Разобрать расхождение приёмки МП','logistician',2,'Сверить документы|Проверить фактическое количество','Расхождение приёмки урегулировано',False,'13'),
 ('packaging_approve','Согласовать упаковку товара','product_manager',2,'Проверить маркировку|Согласовать макет','Версия упаковки утверждена',False,'15'),
 ('card_approve','Согласовать карточку товара','marketplace_manager',2,'Проверить текст и фото|Подтвердить характеристики','Версия карточки утверждена',False,'15'),
 ('moderation_rejected','Разобрать отклонение модерации','marketplace_manager',1,'Проверить причину отказа|Подготовить исправление','Карточка прошла модерацию',False,'15'),
 ('price_out_of_corridor','Проверить цену вне коридора','marketplace_manager',1,'Проверить текущую цену|Сверить экономику|Согласовать изменение','Цена возвращена в допустимый коридор',False,'12'),
 ('drr_exceeded','Проверить превышение ДРР','marketplace_manager',1,'Проверить расходы и продажи|Подготовить решение','ДРР возвращён в допустимый диапазон',False,'12'),
 ('stock_low','Пополнить остаток товара','buyer',1,'Проверить спрос|Сверить поставки в пути|Подготовить закупку','Остаток достиг порога правила',True,'13'),
 ('stock_overstock','Разобрать избыточный запас','buyer',3,'Сверить спрос|Проверить сроки годности|Подготовить план','Запас вернулся в допустимый диапазон',False,'13'),
 ('review_escalation','Проверить опасный отзыв','product_manager',1,'Проверить содержание|Передать вопрос качества|Зафиксировать безопасный ответ','Проверка качества завершена',False,'12'),
 ('unmatched_finance_lines','Разнести финансовые операции','finance',2,'Проверить строки отчёта|Сопоставить операции','Повторный импорт пакета не содержит неизвестных статей',True,'11'),
 ('payout_mismatch','Сверить расхождение выплаты','finance',2,'Сверить отчёт|Проверить комиссии|Зафиксировать объяснение','Повторная сверка выплаты укладывается в допуск',True,'11'),
 ('pnl_negative_sku','Разобрать отрицательную прибыль SKU','finance',2,'Проверить расходы|Сверить цены|Подготовить решение','Прибыль восстановлена либо решение зафиксировано',False,'11'),
 ('token_expiring','Продлить доступ к интеграции','admin',1,'Проверить срок доступа|Обновить ссылку на секрет','Срок доступа продлён',False,'05'),
 ('token_invalid','Проверить недействующий доступ','admin',1,'Проверить настройки кабинета|Проверить статус доступа','Доступ восстановлен',False,'05'),
 ('data_quality_failed','Разобрать ошибку качества данных','admin',1,'Изучить ошибку|Проверить источник|Зафиксировать исправление','Проверки качества данных проходят',False,'02'),
 ('quality_doc_expiring','Продлить документ качества','product_manager',3,'Проверить документ|Запросить актуальную версию','Документ обновлён и проверен',False,'18'),
 ('marking_codes_low','Пополнить коды маркировки','logistician',2,'Проверить потребность|Сверить доступные коды','Запас кодов достаточен',False,'18'),
]
CATALOG = {code: dict(code=code,title=title,role=role,calendar_sla_minutes=days*1440,
 checklist=[dict(key='item_'+str(i+1),label=label) for i,label in enumerate(items.split('|'))],
 autoclose_criterion=criterion,automatic_resolution_supported=supported,
 source_block=block,bpmn_link=None,requires_team_validation=True) for code,title,role,days,items,criterion,supported,block in SPECS}


def visible(user, spec):
    return bool(effective_roles(user) & {'head','admin','viewer'}) or spec['role'] in effective_roles(user)


@router.get('')
def catalogue(response: Response, user=Depends(require('tasks.read'))):
    response.headers['Cache-Control']='no-store'
    return {'rows':[s for s in CATALOG.values() if visible(user,s)],'bpmn_available':False,
            'sla_basis':'calendar_minutes_local_defaults','manual_copies_autoclose':False}


class Create(BaseModel):
    title: str | None = Field(default=None,min_length=3,max_length=200)
    assignee_id: str | None = None
    due_minutes: int | None = Field(default=None,ge=1,le=525600)
    business_minutes: int | None = Field(default=None, ge=1, le=100000)
    @model_validator(mode='after')
    def single_basis(self):
        if self.business_minutes is not None and self.due_minutes is not None:
            raise ValueError('Выберите один способ расчёта срока')
        return self
    @field_validator('title')
    @classmethod
    def clean(cls,value):
        if value is not None and len(value.strip())<3: raise ValueError('Введите название задачи')
        return value.strip() if value is not None else None


@router.post('/{code}/create', status_code=201)
def create(code: str, body: Create, user=Depends(require('tasks.write')),db=Depends(db_session)):
    return create_from_spec(code, body, user, db)


def create_from_spec(code, body, user, db, *, template_steps=None):
    spec=CATALOG.get(code)
    if not spec: raise HTTPException(404,'Тип задачи не найден')
    manager=bool(effective_roles(user) & {'head','admin'})
    if not manager and spec['role'] not in effective_roles(user): raise HTTPException(403,'Можно создавать задачи только своей роли')
    if body.assignee_id:
        employee=assignee(db,body.assignee_id,spec['role'],user['tenant_id'])
        if not manager and employee.subject!=user['id']: raise HTTPException(403,'Можно назначить задачу только на себя')
    started = now()
    due = started + timedelta(minutes=body.due_minutes or spec['calendar_sla_minutes'])
    snapshot = {}
    if body.business_minutes is not None:
        from .business_calendar import calendar_for, calculate_deadline
        config = calendar_for(db, user['tenant_id'])
        try:
            calculated = calculate_deadline(config, started, body.business_minutes)
        except ValueError as error:
            raise HTTPException(422, str(error))
        due = calculated['due_at']
        snapshot = {'basis': 'business_minutes', 'work_minutes': body.business_minutes,
                    'calendar': config, 'started_at': started.isoformat(), 'due_at': due.isoformat()}
    task=Task(tenant_id=user['tenant_id'],title=body.title or spec['title'],role=spec['role'],
        source='manual',type_code=code,assignee_id=body.assignee_id,
        due_at=due, sla_snapshot=snapshot,
        checklist=[{**entry,'done':False} for entry in spec['checklist']] if template_steps is None else [{'key':f'item_{i+1}','label':label,'done':False} for i,label in enumerate(template_steps)])
    db.add(task);record_created(db,task,mode="manual",source_kind="task.template_created",actor=user.get("id") or None,at=started)
    from ..services.personal_notifications import assigned
    assigned(db,task)
    log(db,user,'task.created_from_template',{'id':task.id,'type_code':code,'role':task.role,'assignee_id':task.assignee_id})
    db.commit()
    from ..main import task_dict
    return task_dict(task,db,user)


class Checklist(BaseModel):
    version: int = Field(ge=1)
    done_keys: list[str] = Field(max_length=20)


@router.get('/tasks')
def template_tasks(user=Depends(require('tasks.read')),db=Depends(db_session)):
    from ..main import visible_tasks, task_dict
    return [task_dict(t,db,user) for t in visible_tasks(db,user) if t.type_code in CATALOG]


@router.put('/tasks/{identity}/checklist')
def checklist(identity: str,body: Checklist,user=Depends(require('tasks.write')),db=Depends(db_session)):
    task=owned(db,Task,identity,user['tenant_id'])
    if not can_work(db,task,user): raise HTTPException(403,'Задача назначена другому исполнителю')
    if task.status in {'done','cancelled'}: raise HTTPException(422,'Чек-лист закрытой задачи изменять нельзя')
    spec=CATALOG.get(task.type_code)
    if not spec: raise HTTPException(422,'У задачи нет типового чек-листа')
    # Frozen task snapshot survives future catalogue label or order changes.
    entries=task.checklist
    if not isinstance(entries,list) or not entries or any(not isinstance(item,dict) or not isinstance(item.get('key'),str) or not isinstance(item.get('label'),str) for item in entries):
        raise HTTPException(422,'Чек-лист задачи повреждён; нужна проверка администратора')
    keys={item['key'] for item in entries}
    if len(set(body.done_keys))!=len(body.done_keys) or not set(body.done_keys)<=keys:
        raise HTTPException(422,'Передайте только уникальные пункты типового чек-листа')
    claim(db,task,body.version)
    task.checklist=[{'key':entry['key'],'label':entry['label'],'done':entry['key'] in body.done_keys} for entry in entries]
    log(db,user,'task.checklist_changed',{'id':task.id,'done_keys':body.done_keys})
    db.commit()
    from ..main import task_dict
    return task_dict(task,db,user)
