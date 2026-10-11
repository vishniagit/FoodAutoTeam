"""Manual RFQ snapshots and internal reminders; no external transport."""
import hashlib,json
from datetime import timezone
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU,Task,now
from ..workspace_models import Supplier
from ..food_models import FoodSpecification
from ..rfq_models import RFQRequest
from .operations import owned,exception_task,resolve_task


def utc(value):return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def fingerprint(values):
    return hashlib.sha256(json.dumps(values,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()).hexdigest()


def source_snapshot(db,tenant,supplier_id,sku_id):
    supplier=owned(db,Supplier,supplier_id,tenant);sku=owned(db,SKU,sku_id,tenant)
    db.refresh(supplier);db.refresh(sku)
    food=db.scalar(select(FoodSpecification).where(FoodSpecification.tenant_id==tenant,FoodSpecification.sku_id==sku_id).with_for_update().execution_options(populate_existing=True))
    fields=('id','version','ingredients','allergens','energy_kcal','protein_g','fat_g','carbs_g','net_weight_g','shelf_life_days','storage','manufacturer_name','manufacturer_address','source_note','facts_confirmed')
    food_values={key:getattr(food,key) for key in fields} if food else None
    if food_values:
        for key,value in food_values.items():
            if value is not None and key in ('energy_kcal','protein_g','fat_g','carbs_g','net_weight_g'):food_values[key]=str(value)
    return {'sku':{key:getattr(sku,key) for key in ('id','version','code','name','category','status')},
        'supplier':{key:getattr(supplier,key) for key in ('id','version','name','country','language','status','moq','pack_size','lead_days')},'food':food_values}


def render_text(snapshot,quantity,deadline,conditions,source):
    sku=snapshot['sku'];supplier=snapshot['supplier'];food=snapshot['food']
    lines=[f"Запрос коммерческого предложения для {supplier['name']}",f"Товар: {sku['name']} ({sku['code']}), версия справочника {sku['version']}.",
        f'Количество: {quantity} единиц.',f'Просим ответить до {utc(deadline).isoformat()} (UTC).',
        'Технические условия, предоставленные командой:',conditions,f'Источник технических условий: {source}.']
    if food:
        lines.extend([f"Справочная спецификация продукта: версия {food['version']}; факты {'подтверждены пользователем' if food['facts_confirmed'] else 'не подтверждены'}.",
            f"Источник спецификации: {food['source_note'] or 'не указан'}.",f"Состав: {food['ingredients'] or 'нет данных'}.",
            f"Аллергены: {', '.join(food['allergens']) if food['allergens'] is not None else 'нет данных'}.",
            f"Масса нетто, г: {food['net_weight_g'] if food['net_weight_g'] is not None else 'нет данных'}; срок годности, дней: {food['shelf_life_days'] if food['shelf_life_days'] is not None else 'нет данных'}.",f"Хранение: {food['storage'] or 'нет данных'}."])
    else:lines.append('Спецификация продукта не заполнена; используйте технические условия выше.')
    lines.append('Просим указать цену по объёмам, MOQ, кратность упаковки, срок производства, условия оплаты, Incoterms, состав и упаковку, срок годности, сертификаты и стоимость образцов. Доставку, пошлины, налоги, сертификацию, валюту и курс расчётов просим указать отдельно.')
    lines.append('Текст подготовлен на русском языке. Перевод и отправка выполняются пользователем; автоматического перевода и обратной проверки нет.')
    text='\n'.join(lines)
    if len(text)>24000:raise HTTPException(422,'Текст запроса превышает 24 000 символов; сократите технические условия')
    return text


def reminder_ref(row):return f'{row.id}:{row.cycle}'


def resolve_reminder(db,row):resolve_task(db,row.tenant_id,'rfq_response_overdue',reminder_ref(row))


def rfq_scan(db,instant=None):
    """Caller owns commit; terminal cycles never regenerate reminder tasks."""
    instant=utc(instant or now());waiting=0
    for row in db.scalars(select(RFQRequest).where(RFQRequest.status=='waiting',RFQRequest.deadline_at<instant).with_for_update()):
        existing=db.scalar(select(Task.id).where(Task.tenant_id==row.tenant_id,Task.source=='rfq_response_overdue',Task.object_ref==reminder_ref(row)))
        if not existing:
            exception_task(db,row.tenant_id,'rfq_response_overdue',reminder_ref(row),
                f"Проверить ответ поставщика по запросу КП {row.source_snapshot['sku']['code']}",'buyer')
        waiting+=1
    return {'overdue_waiting':waiting}
