"""Customer orders over CRM with immutable links to stock issues and cash facts.

An order never issues inventory or creates a second cash operation. A manager
declares which existing stock document fulfils a line; finance explicitly
attributes an existing incoming operation to this customer and order.
"""
from copy import deepcopy
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal
from uuid import UUID, uuid5, NAMESPACE_URL
import json

from fastapi import HTTPException
from pydantic import Field, field_validator, model_validator
from sqlalchemy import String, LargeBinary, cast, func, select

from ..calculation_models import CalculationRecord as Record
from ..models import SKU, Task
from ..workspace_models import Customer, Deal, InventoryIssue
from ..opex_models import OpexEntry
from ..security import permissions
from .audit import log
from .catalog_code_reservation import writer_lease
from .discovery_contracts import Strict
from .marketplace_reports import today
from .product_cost_history import DatedCosts
from .replenishment import digest
from .task_access import can_work
from . import cash_ledger

ROOT, EVENT = 'b2b_order', 'b2b_order_event'
MAX_SNAPSHOT_BYTES = 262144
MAX_QUERY_BYTES = 8*1024*1024
MAX_EVENTS = 500
CENT = Decimal('.01')


class LineInput(Strict):
    sku_id: str = Field(min_length=1, max_length=100)
    sku_version: int = Field(ge=1, strict=True)
    quantity: int = Field(ge=1, le=1000000, strict=True)
    unit_price: Decimal = Field(gt=0, le=1000000000, max_digits=18, decimal_places=2)

    @field_validator('unit_price', mode='before')
    @classmethod
    def exact(cls, value):
        if isinstance(value, (bool,float)): raise ValueError('Цена задаётся точной десятичной строкой')
        return value


class CreateInput(Strict):
    request_key: UUID
    deal_id: str = Field(min_length=1, max_length=100)
    deal_version: int = Field(ge=1, strict=True)
    reference: str = Field(min_length=3, max_length=120)
    source_ref: str = Field(min_length=3, max_length=1000)
    note: str = Field(default='', max_length=2000)
    delivery_on: date
    payment_due_on: date
    lines: list[LineInput] = Field(min_length=1, max_length=50)
    repeat_of: str | None = Field(None, max_length=100)

    @model_validator(mode='after')
    def dates_and_lines(self):
        if len({line.sku_id for line in self.lines}) != len(self.lines): raise ValueError('Каждый товар указывается один раз')
        if not date(2000,1,1) <= self.delivery_on <= date(2100,12,31) or not date(2000,1,1) <= self.payment_due_on <= date(2100,12,31):
            raise ValueError('Дата должна быть в пределах 2000–2100')
        if sum(line.unit_price*line.quantity for line in self.lines) > Decimal('1000000000000'):
            raise ValueError('Сумма заказа превышает поддерживаемый предел')
        return self


class EventInput(Strict):
    request_key: UUID
    revision: int = Field(ge=1, le=MAX_EVENTS, strict=True)
    action: Literal['revise','confirm','cancel','shipment','payment','payment_void','shipment_void','complete','reopen']
    source_ref: str = Field(min_length=3, max_length=1000)
    note: str = Field(min_length=3, max_length=2000)
    occurred_on: date
    sku_id: str | None = Field(None, max_length=100)
    quantity: int | None = Field(None, ge=1, le=1000000, strict=True)
    inventory_issue_id: str | None = Field(None, max_length=100)
    cash_entry_id: str | None = Field(None, max_length=100)
    source_hash: str | None = Field(None, pattern=r'^[a-f0-9]{64}$')
    amount: Decimal | None = Field(None, gt=0, le=1000000000000, max_digits=18, decimal_places=2)
    customer_id: str | None = Field(None, max_length=100)
    attribution: Literal['confirmed_customer_order'] | None = None
    target_event_id: str | None = Field(None, max_length=100)
    lines: list[LineInput] | None = Field(None,min_length=1,max_length=50)
    delivery_on: date | None = None
    payment_due_on: date | None = None

    @field_validator('amount', mode='before')
    @classmethod
    def exact(cls,value):
        if isinstance(value,(float,bool)): raise ValueError('Сумма задаётся точной десятичной строкой')
        return value

    @model_validator(mode='after')
    def actual_date(self):
        if not date(2000,1,1) <= self.occurred_on <= today(): raise ValueError('Фактическое действие не датируется будущим числом')
        if self.lines and (len({line.sku_id for line in self.lines})!=len(self.lines) or sum(line.unit_price*line.quantity for line in self.lines)>Decimal('1000000000000')):
            raise ValueError('Проверьте повторяющиеся товары и общую сумму заказа')
        if any(value and not date(2000,1,1)<=value<=date(2100,12,31) for value in (self.delivery_on,self.payment_due_on)):
            raise ValueError('Дата должна быть в пределах 2000–2100')
        return self


def money(value):
    return str(Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)) if value is not None else None


def require_read(user):
    if not permissions(user) & {'crm.read','finance.read'}:
        raise HTTPException(403, 'Нет права читать заказы клиентов')


def financial(user):
    return 'finance.read' in permissions(user)


def permitted_owner(db, user, state):
    if 'crm.write' not in permissions(user): raise HTTPException(403, 'Нет права изменять заказ клиента')
    deal = db.scalar(select(Deal).where(Deal.tenant_id==user['tenant_id'],Deal.id==state['deal_id']).with_for_update())
    if deal is None: raise HTTPException(404, 'Сделка не найдена')
    if not can_work(db, Task(role=deal.owner_role,assignee_id=deal.assignee_id), user):
        raise HTTPException(403, 'Заказ изменяет ведущий сделку или руководитель')
    return deal


def snapshot_size(db):
    value=cast(Record.snapshot,String)
    return func.octet_length(value) if db.get_bind().dialect.name=='postgresql' else func.length(cast(value,LargeBinary))


def records(db, query, *, maximum=100, byte_limit=MAX_QUERY_BYTES, lock=False):
    size=snapshot_size(db)
    count,total=db.execute(query.order_by(None).with_only_columns(func.count(Record.id),func.sum(size))).one()
    if count>maximum or (total or 0)>byte_limit:
        raise HTTPException(409, 'История заказа превышает поддерживаемые границы')
    if count and db.scalar(query.order_by(None).with_only_columns(func.max(size)))>MAX_SNAPSHOT_BYTES:
        raise HTTPException(409, 'Слишком большой снимок заказа')
    rows=list(db.scalars(query.with_for_update() if lock else query))
    for row in rows:
        if not isinstance(row.snapshot,dict) or digest(row.snapshot)!=row.fingerprint:
            raise HTTPException(409, 'Нарушена целостность истории заказа')
    return rows


def root(db,user,identity,lock=False):
    query=select(Record).where(Record.tenant_id==user['tenant_id'],Record.id==identity,Record.kind==ROOT)
    rows=records(db,query,maximum=1,lock=lock)
    if not rows: raise HTTPException(404,'Заказ клиента не найден')
    return rows[0]


def chain(db,user,first):
    rows=records(db,select(Record).where(Record.tenant_id==user['tenant_id'],Record.kind==EVENT,
        Record.snapshot['order_id'].as_string()==first.id).order_by(Record.snapshot['revision'].as_integer()),maximum=MAX_EVENTS)
    previous=first
    for row in rows:
        if row.snapshot.get('revision')!=previous.snapshot['revision']+1 or row.snapshot.get('previous_hash')!=previous.fingerprint:
            raise HTTPException(409,'Нарушена последовательность истории заказа')
        previous=row
    return [first,*rows]


def request_hash(user,body,identity=None):
    return digest({'author':user['id'],'order_id':identity,'body':body.model_dump(mode='json')})


def replay(db,user,body,identity=None):
    rows=records(db,select(Record).where(Record.tenant_id==user['tenant_id'],Record.request_key==str(body.request_key)),maximum=1)
    if not rows: return None
    row=rows[0]
    if row.kind not in {ROOT,EVENT} or row.request_hash!=request_hash(user,body,identity):
        raise HTTPException(409,'Ключ запроса уже использован для другого действия')
    return row


def incoming_snapshot(row):
    if row.amount is None or not row.amount.is_finite() or row.amount<=0:
        raise HTTPException(409,'Некорректная сумма исходного поступления')
    return {'id':row.id,'version':row.version,'day':str(row.day),'amount':money(row.amount),'direction':row.direction,
        'kind':row.kind,'planned':row.planned,'review':row.review,'account':row.account,'counterparty':row.counterparty,
        'deleted':row.deleted_at is not None}


def issue_snapshot(row):
    if type(row.quantity) is not int or row.quantity<=0: raise HTTPException(409,'Некорректное исходное складское количество')
    return {'id':row.id,'sku_id':row.sku_id,'quantity':row.quantity,'reference':row.reference,'purpose':row.purpose,'created_at':str(row.created_at)}


def sources(db,user,states):
    tenant=user['tenant_id']
    cash_ids={p['cash_entry_id'] for state in states for p in state['payments'] if not p.get('void')}
    issue_ids={s['inventory_issue_id'] for state in states for s in state['shipments'] if not s.get('void')}
    incoming={row.id:row for row in db.scalars(cash_ledger.visible_query(db,user,include_deleted=True).where(OpexEntry.id.in_(cash_ids)))} if cash_ids else {}
    issues={row.id:row for row in db.scalars(select(InventoryIssue).where(InventoryIssue.tenant_id==tenant,InventoryIssue.id.in_(issue_ids)))} if issue_ids else {}
    deals={row.id:row for row in db.scalars(select(Deal).where(Deal.tenant_id==tenant,Deal.id.in_({s['deal_id'] for s in states})))} if states else {}
    return incoming,issues,deals


def totals(state,incoming,issues):
    lines=state['lines'];total=sum((Decimal(l['unit_price'])*l['quantity'] for l in lines),Decimal(0))
    shipped={l['sku_id']:0 for l in lines};warnings=[];revenue=Decimal(0);cogs=Decimal(0);known_cost=True
    for shipment in state['shipments']:
        if shipment.get('void'): continue
        source=issues.get(shipment['inventory_issue_id'])
        if source is None or digest(issue_snapshot(source))!=shipment['source_hash']:
            warnings.append('Отгрузка '+shipment['source_ref']+' требует сверки источника');continue
        line=next(l for l in lines if l['sku_id']==shipment['sku_id'])
        shipped[line['sku_id']]+=shipment['quantity'];revenue+=Decimal(line['unit_price'])*shipment['quantity']
        if shipment['unit_cost'] is None: known_cost=False
        else: cogs+=Decimal(shipment['unit_cost'])*shipment['quantity']
    paid=Decimal(0)
    for payment in state['payments']:
        if payment.get('void'): continue
        source=incoming.get(payment['cash_entry_id'])
        if source is None or digest(incoming_snapshot(source))!=payment['source_hash']:
            warnings.append('Связь оплаты '+payment['source_ref']+' требует сверки источника');continue
        paid+=Decimal(payment['amount'])
    complete=not warnings
    return {'total':money(total),'shipped_value':money(revenue) if complete else None,'paid':money(paid) if complete else None,
        'known_paid':money(paid),'remaining_payment':money(total-paid) if complete else None,
        'receivable':money(max(Decimal(0),revenue-paid)) if complete else None,
        'overdue_receivable':money(max(Decimal(0),revenue-paid)) if complete and state['payment_due_on']<str(today()) else '0.00' if complete else None,
        'cogs':money(cogs) if known_cost and complete else None,'contribution':money(revenue-cogs) if known_cost and complete else None,
        'contribution_basis':'dated_catalog_cost_estimate',
        'shipped':shipped,'complete':complete,'warnings':warnings}


def present(db,user,row,source_rows=None):
    state=deepcopy(row.snapshot['state'])
    incoming,issues,deals=source_rows or sources(db,user,[state])
    summary=totals(state,incoming,issues)
    for line in state['lines']:
        line.pop('unit_cost',None)
        line['shipped_quantity']=summary['shipped'][line['sku_id']]
        line['remaining_quantity']=line['quantity']-line['shipped_quantity']
    if not financial(user):
        summary.pop('cogs',None);summary.pop('contribution',None);summary.pop('contribution_basis',None)
    for shipment in state['shipments']: shipment.pop('unit_cost',None)
    # Details contain only attribution evidence, never bank account secrets or
    # payroll fields. Raw cash sources require the existing finance endpoint.
    deal=deals.get(state['deal_id'])
    can_edit=bool('crm.write' in permissions(user) and deal and can_work(db,Task(role=deal.owner_role,assignee_id=deal.assignee_id),user))
    state.update(id=row.snapshot['order_id'],revision=row.snapshot['revision'],summary={k:v for k,v in summary.items() if k!='shipped'},
        can_edit=can_edit,can_record_payment='finance.write' in permissions(user),currency='RUB',
        external_writes=0,financial_basis='dated_catalog_cost_estimate',dispatch_basis='linked_inventory_issue_quantities')
    return state


def listing(db,user,*,deal_id=None,customer_id=None,offset=0,limit=25):
    require_read(user)
    filters=[Record.tenant_id==user['tenant_id'],Record.kind==ROOT]
    if deal_id: filters.append(Record.snapshot['state']['deal_id'].as_string()==deal_id)
    if customer_id: filters.append(Record.snapshot['state']['customer_id'].as_string()==customer_id)
    ids=list(db.scalars(select(Record.id).where(*filters).order_by(Record.created_at.desc(),Record.id.desc()).offset(offset).limit(limit+1)))
    chosen=ids[:limit]
    if not chosen: return {'items':[],'has_more':False,'offset':offset}
    ranked=select(Record.id,func.row_number().over(partition_by=Record.snapshot['order_id'].as_string(),
        order_by=Record.snapshot['revision'].as_integer().desc()).label('rank')).where(Record.tenant_id==user['tenant_id'],
        Record.kind.in_([ROOT,EVENT]),Record.snapshot['order_id'].as_string().in_(chosen)).subquery()
    latest=records(db,select(Record).join(ranked,ranked.c.id==Record.id).where(ranked.c.rank==1),maximum=limit)
    source_rows=sources(db,user,[r.snapshot['state'] for r in latest]);by_id={r.snapshot['order_id']:r for r in latest}
    return {'items':[present(db,user,by_id[i],source_rows) for i in chosen], 'has_more':len(ids)>limit,'offset':offset}


def append(db,user,body,snapshot,identity):
    if len(json.dumps(snapshot,ensure_ascii=False).encode())>MAX_SNAPSHOT_BYTES:
        raise HTTPException(422,'Слишком большой заказ: сократите число действий')
    row=Record(id=identity,tenant_id=user['tenant_id'],sku_id=None,kind=ROOT if snapshot['revision']==1 else EVENT,
        request_key=str(body.request_key),request_hash=request_hash(user,body,None if snapshot['revision']==1 else snapshot['order_id']),
        snapshot=snapshot,fingerprint=digest(snapshot),created_by=user['id'])
    db.add(row);db.flush()
    log(db,user,'b2b.order_'+snapshot['action'],{'id':snapshot['order_id'],'revision':snapshot['revision'],'reference':snapshot['state']['reference']})
    return row


def checked_lines(db,user,items):
    skus={s.id:s for s in db.scalars(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id.in_([l.sku_id for l in items])).order_by(SKU.id).with_for_update())}
    lines=[]
    for line in items:
        sku=skus.get(line.sku_id)
        if sku is None or sku.status!='active': raise HTTPException(404,'Товар недоступен для заказа')
        if sku.version!=line.sku_version: raise HTTPException(409,'Товар изменился; обновите состав заказа')
        lines.append({'sku_id':sku.id,'sku_version':sku.version,'code':sku.code,'name':sku.name,'quantity':line.quantity,'unit_price':money(line.unit_price)})
    return lines


def create(db,user,body):
    if 'crm.write' not in permissions(user): raise HTTPException(403,'Нет права создавать заказ клиента')
    writer_lease(db)
    old=replay(db,user,body)
    if old: return {**present(db,user,chain(db,user,root(db,user,old.snapshot['order_id']))[-1]),'unchanged':True}
    state={'deal_id':body.deal_id}
    deal=permitted_owner(db,user,state)
    if deal.version!=body.deal_version: raise HTTPException(409,'Сделка изменилась; обновите её перед заказом')
    if deal.stage=='lost': raise HTTPException(422,'Сделка проиграна: сначала верните её в работу')
    customer=db.scalar(select(Customer).where(Customer.tenant_id==user['tenant_id'],Customer.id==deal.customer_id).with_for_update())
    if customer is None or not customer.active: raise HTTPException(422,'Выберите действующего клиента')
    if body.repeat_of:
        prior=chain(db,user,root(db,user,body.repeat_of))[-1]
        previous=prior.snapshot['state']
        if previous['customer_id']!=customer.id or previous['status']!='completed':
            raise HTTPException(422,'Повторный заказ создаётся для того же клиента после выполненного заказа')
        incoming,issues,_=sources(db,user,[previous]);previous_totals=totals(previous,incoming,issues)
        if not previous_totals['complete'] or any(previous_totals['shipped'][line['sku_id']]!=line['quantity'] for line in previous['lines']):
            raise HTTPException(409,'Исходный заказ требует сверки источников перед подтверждением повтора')
        state['repeat_source_fingerprint']=prior.fingerprint
    existing=db.scalar(select(Record.id).where(Record.tenant_id==user['tenant_id'],Record.kind==ROOT,
        Record.snapshot['state']['customer_id'].as_string()==customer.id,Record.snapshot['state']['reference'].as_string()==body.reference).limit(1))
    if existing: raise HTTPException(409,'У клиента уже есть заказ с этим номером')
    lines=checked_lines(db,user,body.lines)
    state.update(customer_id=customer.id,customer=customer.company or customer.name,deal=deal.title,reference=body.reference,
        source_ref=body.source_ref,note=body.note,delivery_on=str(body.delivery_on),payment_due_on=str(body.payment_due_on),
        repeat_of=body.repeat_of,status='draft',lines=lines,shipments=[],payments=[])
    identity=str(uuid5(NAMESPACE_URL,user['tenant_id']+':b2b-order:'+str(body.request_key)))
    row=append(db,user,body,{'order_id':identity,'revision':1,'action':'created','previous_hash':None,'source_ref':body.source_ref,
        'note':body.note,'occurred_on':str(today()),'state':state},identity)
    return {**present(db,user,row),'unchanged':False}


def allocated(db,user,field,identity):
    # Allocation events are reserved until an explicit void. A stale cash or
    # stock source never silently frees an amount for a second order.
    events=records(db,select(Record).where(Record.tenant_id==user['tenant_id'],Record.kind==EVENT,
        Record.snapshot['allocation'][field].as_string()==identity),maximum=MAX_EVENTS)
    valid={row.id:row.snapshot['allocation'] for row in events if row.snapshot['action'] in {'payment','shipment'}}
    voids=records(db,select(Record).where(Record.tenant_id==user['tenant_id'],Record.kind==EVENT,
        Record.snapshot['void_event_id'].as_string().in_(valid)),maximum=MAX_EVENTS) if valid else []
    for row in voids: valid.pop(row.snapshot['void_event_id'],None)
    return list(valid.values())


def transition(db,user,identity,body):
    required='finance.write' if body.action in {'payment','payment_void'} else 'crm.write'
    if required not in permissions(user): raise HTTPException(403,'Недостаточно прав для этого действия с заказом')
    writer_lease(db)
    first=root(db,user,identity,lock=True)
    old=replay(db,user,body,identity)
    if old: return {**present(db,user,chain(db,user,first)[-1]),'unchanged':True}
    previous=chain(db,user,first)[-1]
    if previous.snapshot['revision']!=body.revision: raise HTTPException(409,'Заказ изменился; обновите историю')
    state=deepcopy(previous.snapshot['state']);action=body.action
    deal=None
    if action in {'payment','payment_void'}:
        if 'finance.write' not in permissions(user): raise HTTPException(403,'Связь оплаты подтверждает финансист')
    else: deal=permitted_owner(db,user,state)
    if state['status']=='cancelled' or state['status']=='completed' and action not in {'payment','payment_void','reopen'}:
        raise HTTPException(422,'Заказ уже завершён')
    identity_event=str(uuid5(NAMESPACE_URL,user['tenant_id']+':b2b-order:'+identity+':'+str(body.revision+1)))
    extra={}
    if action=='reopen':
        if state['status']!='completed': raise HTTPException(422,'На сверку возвращается выполненный заказ')
        state['status']='confirmed'
    elif action=='revise':
        if state['status']!='draft' or body.lines is None or body.delivery_on is None or body.payment_due_on is None:
            raise HTTPException(422,'Исправление состава и условий доступно для черновика заказа')
        state.update(lines=checked_lines(db,user,body.lines),delivery_on=str(body.delivery_on),payment_due_on=str(body.payment_due_on),source_ref=body.source_ref,note=body.note)
    elif action=='confirm':
        if state['status']!='draft': raise HTTPException(422,'Заказ уже подтверждён')
        if deal.stage=='lost': raise HTTPException(422,'Сделка проиграна: сначала верните её в работу')
        customer=db.scalar(select(Customer).where(Customer.tenant_id==user['tenant_id'],Customer.id==state['customer_id']).with_for_update())
        if customer is None or not customer.active: raise HTTPException(422,'Клиент архивирован: новое подтверждение заказа недоступно')
        state['status']='confirmed'
    elif action=='cancel':
        if any(not p.get('void') for p in [*state['shipments'],*state['payments']]):
            raise HTTPException(422,'Сначала разберите существующие отгрузки и связи оплат')
        state['status']='cancelled'
    elif action in {'shipment','payment'}:
        if state['status'] not in ({'confirmed','completed'} if action=='payment' else {'confirmed'}): raise HTTPException(422,'Сначала подтвердите заказ')
        if action=='shipment':
            if not body.inventory_issue_id or not body.sku_id or body.quantity is None: raise HTTPException(422,'Выберите товар, количество и складское выбытие')
            source=db.scalar(select(InventoryIssue).where(InventoryIssue.tenant_id==user['tenant_id'],InventoryIssue.id==body.inventory_issue_id).with_for_update())
            if source is None: raise HTTPException(404,'Складское выбытие не найдено')
            if source.sku_id!=body.sku_id: raise HTTPException(422,'Выбытие относится к другому товару')
            if digest(issue_snapshot(source))!=body.source_hash: raise HTTPException(409,'Складской документ изменился; перечитайте источник')
            line=next((l for l in state['lines'] if l['sku_id']==body.sku_id),None)
            if line is None: raise HTTPException(422,'Товар отсутствует в заказе')
            already=sum(s['quantity'] for s in state['shipments'] if s['sku_id']==body.sku_id and not s.get('void'))
            allocated_quantity=sum(v['quantity'] for v in allocated(db,user,'inventory_issue_id',source.id))
            if already+body.quantity>line['quantity'] or allocated_quantity+body.quantity>source.quantity:
                raise HTTPException(422,'Количество превышает остаток заказа или складского документа')
            sku=db.scalar(select(SKU).where(SKU.tenant_id==user['tenant_id'],SKU.id==body.sku_id))
            cost=DatedCosts(db,user['tenant_id'],[body.sku_id]).value(sku,body.occurred_on)
            allocation={'id':identity_event,'sku_id':body.sku_id,'quantity':body.quantity,'inventory_issue_id':source.id,
                'source_hash':body.source_hash,'source_ref':body.source_ref,'occurred_on':str(body.occurred_on),'unit_cost':str(cost) if cost is not None else None}
            state['shipments'].append(allocation)
        else:
            if not body.cash_entry_id or body.amount is None or body.customer_id!=state['customer_id'] or body.attribution!='confirmed_customer_order':
                raise HTTPException(422,'Финансист должен явно подтвердить связь поступления с этим клиентом и заказом')
            source=db.scalar(cash_ledger.visible_query(db,user).where(OpexEntry.id==body.cash_entry_id).with_for_update())
            if source is None: raise HTTPException(404,'Поступление не найдено')
            if source.source.get('split_key'): raise HTTPException(422,'Разделённое поступление уже разнесено по частям')
            if source.direction!='in' or source.planned or source.review or source.kind not in {'other_income'}:
                raise HTTPException(422,'Выберите фактическое проверенное поступление от клиента')
            if digest(incoming_snapshot(source))!=body.source_hash: raise HTTPException(409,'Поступление изменилось; перечитайте источник')
            if source.day!=body.occurred_on: raise HTTPException(422,'Дата связи должна совпадать с датой поступления')
            paid=sum((Decimal(p['amount']) for p in state['payments'] if not p.get('void')),Decimal(0))
            total=sum(Decimal(l['unit_price'])*l['quantity'] for l in state['lines'])
            used=sum((Decimal(v['amount']) for v in allocated(db,user,'cash_entry_id',source.id)),Decimal(0))
            if paid+body.amount>total or used+body.amount>source.amount: raise HTTPException(422,'Сумма превышает остаток заказа или нераспределённого поступления')
            allocation={'id':identity_event,'cash_entry_id':source.id,'amount':money(body.amount),'source_hash':body.source_hash,
                'source_ref':body.source_ref,'occurred_on':str(body.occurred_on),'customer_id':body.customer_id,'attribution':body.attribution}
            state['payments'].append(allocation)
        extra['allocation']=allocation
    elif action in {'payment_void','shipment_void'}:
        target=state['payments'] if action=='payment_void' else state['shipments']
        chosen=next((p for p in target if p['id']==body.target_event_id),None)
        if chosen is None or chosen.get('void'): raise HTTPException(422,'Действующая связь не найдена')
        chosen['void']=True;extra['void_event_id']=body.target_event_id
    else:
        if state['status']!='confirmed': raise HTTPException(422,'Сначала подтвердите заказ')
        incoming,issues,_=sources(db,user,[state]);summary=totals(state,incoming,issues)
        if not summary['complete'] or any(summary['shipped'][l['sku_id']]!=l['quantity'] for l in state['lines']):
            raise HTTPException(422,'Заказ выполняется после отгрузки всех позиций и сверки источников')
        state['status']='completed'
    snapshot={'order_id':identity,'revision':body.revision+1,'previous_hash':previous.fingerprint,'action':action,
        'source_ref':body.source_ref,'note':body.note,'occurred_on':str(body.occurred_on),'state':state,**extra}
    row=append(db,user,body,snapshot,identity_event)
    return {**present(db,user,row),'unchanged':False}


def cash_options(db,user,q='',offset=0):
    if 'finance.read' not in permissions(user): raise HTTPException(403,'Источники оплаты доступны финансисту')
    query=cash_ledger.visible_query(db,user).where(OpexEntry.direction=='in',OpexEntry.kind=='other_income',OpexEntry.planned.is_(False),OpexEntry.review.is_(False),OpexEntry.source['split_key'].as_string().is_(None))
    if q: query=query.where(OpexEntry.counterparty.icontains(q,autoescape=True)|OpexEntry.note.icontains(q,autoescape=True))
    rows=list(db.scalars(query.order_by(OpexEntry.day.desc(),OpexEntry.id).offset(offset).limit(26)))
    return {'items':[{'id':r.id,'day':str(r.day),'amount':money(r.amount),'counterparty':r.counterparty,'source_hash':digest(incoming_snapshot(r))} for r in rows[:25]],'has_more':len(rows)>25}


def deal_options(db,user,q='',offset=0,identity=None):
    if 'crm.read' not in permissions(user): raise HTTPException(403,'Выбор сделки требует права CRM')
    query=select(Deal,Customer.company,Customer.name).join(Customer,(Customer.id==Deal.customer_id)&(Customer.tenant_id==Deal.tenant_id)).where(
        Deal.tenant_id==user['tenant_id'],Deal.stage!='lost',Customer.active.is_(True))
    if identity: query=query.where(Deal.id==identity)
    if q: query=query.where(Deal.title.icontains(q,autoescape=True)|Customer.company.icontains(q,autoescape=True)|Customer.name.icontains(q,autoescape=True))
    rows=list(db.execute(query.order_by(Deal.title,Deal.id).offset(offset).limit(11)))
    return {'items':[{'id':d.id,'version':d.version,'title':d.title,'customer':company or name,'customer_id':d.customer_id} for d,company,name in rows[:10]],'has_more':len(rows)>10}


def issue_options(db,user,sku_id,offset=0):
    require_read(user)
    if not db.scalar(select(SKU.id).where(SKU.tenant_id==user['tenant_id'],SKU.id==sku_id)): raise HTTPException(404,'Товар не найден')
    rows=list(db.scalars(select(InventoryIssue).where(InventoryIssue.tenant_id==user['tenant_id'],InventoryIssue.sku_id==sku_id)
        .order_by(InventoryIssue.created_at.desc(),InventoryIssue.id).offset(offset).limit(26)))
    return {'items':[{'id':r.id,'quantity':r.quantity,'reference':r.reference,'source_hash':digest(issue_snapshot(r))} for r in rows[:25]],'has_more':len(rows)>25}
