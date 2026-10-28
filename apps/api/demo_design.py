from pathlib import Path
from datetime import timedelta
import hashlib
from sqlalchemy import select
from .models import SKU, now
from .workspace_models import BrandPreset, DesignAsset, Customer, Deal
from .domains.design import png_info
from .demo_workspace import demo_seed_disabled


def seed_creative_workspace(db):
    if demo_seed_disabled(db): return
    tenant='demo'
    sku=db.scalar(select(SKU).where(SKU.tenant_id==tenant,SKU.code=='ST-001'))
    preset_id='demo-brand-preset-v06'
    if not db.get(BrandPreset,preset_id):
        db.add(BrandPreset(id=preset_id,tenant_id=tenant,name='Натуральная коллекция · демо',background='#F3F1E9',accent='#25644B',text_color='#20392C',font='Georgia'))
    source=Path(__file__).resolve().parents[2]/'artifacts/design/granola-studio-v1.png'
    if sku and source.is_file() and not db.get(DesignAsset,'demo-granola-source-v06'):
        data=source.read_bytes();width,height=png_info(data)
        db.add(DesignAsset(id='demo-granola-source-v06',tenant_id=tenant,sku_id=sku.id,name='Гранола · демонстрационное AI-фото',kind='source',rights='Синтетическое изображение, созданное imagegen для демонстрации. Внешний вид реального товара не подтверждён.',data=data,width=width,height=height,sha256=hashlib.sha256(data).hexdigest(),creator='demo:seed'))
    customer_id='demo-crm-customer-v06'
    if not db.get(Customer,customer_id):
        db.add(Customer(id=customer_id,tenant_id=tenant,name='Демо: магазин полезных продуктов',company='Демонстрационная организация',email='',phone='',source='demo',note='Синтетический клиент для проверки CRM.'))
        db.add(Deal(id='demo-crm-deal-v06',tenant_id=tenant,customer_id=customer_id,title='Первая оптовая поставка гранолы · демо',amount='25000.50',owner_role='marketplace_manager',expected_on=now().date()+timedelta(days=7)))
    db.commit()
