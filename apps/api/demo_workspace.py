"""Explicit demo fixtures. Never called for a working organization."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from .models import Audit, SKU, now
from .workspace_models import ContentCard, FinanceLine, Idea, ImportBatch, ProductPolicy, PurchaseOrder, Quote, Review, Supplier


DEMO_REMOVAL_ACTION = 'demo.seed_removed'


def demo_seed_disabled(db):
    """A cleaned working tenant must never receive examples again, even in demo-login mode."""
    return db.scalar(select(Audit.id).where(Audit.tenant_id == 'demo', Audit.action == DEMO_REMOVAL_ACTION).limit(1)) is not None


def seed_workspace(db):
    if demo_seed_disabled(db): return
    if db.scalar(select(ImportBatch).where(ImportBatch.tenant_id == 'demo', ImportBatch.stream == 'demo.bootstrap', ImportBatch.source_key == 'v03')):
        return
    products = db.scalars(select(SKU).where(SKU.tenant_id == 'demo', SKU.status == 'active').order_by(SKU.code)).all()
    if not products: return
    supplier = Supplier(tenant_id='demo', name='Демо: Мастерская натуральных продуктов', country='Россия', language='Русский', status='active', lead_days=14, moq=50, pack_size=10)
    db.add(supplier)
    db.flush()
    day = now().date() - timedelta(days=1)
    batch = ImportBatch(tenant_id='demo', stream='finance:demo', source_key='demo-week', payload_hash='demo-v03', payload={'demo': True, 'origin': 'Synthetic examples; not an accounting report'}, row_count=len(products)*3)
    db.add(batch)
    db.flush()
    for product in products:
        if not db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == 'demo', ProductPolicy.sku_id == product.id)):
            db.add(ProductPolicy(tenant_id='demo', sku_id=product.id, price_floor=product.price*Decimal('0.8'), price_ceiling=product.price*Decimal('1.2')))
        for article, amount in [('revenue', product.price*10), ('cost', -product.cost*10), ('commission', -product.price*Decimal('1.5'))]:
            db.add(FinanceLine(tenant_id='demo', batch_id=batch.id, source_id=product.code+':'+article, sku_id=product.id, day=day, channel='WB', account='Демо', article=article, amount=amount.quantize(Decimal('0.01')), quantity=10 if article=='revenue' else 0))
    sku = products[0]
    db.add(PurchaseOrder(tenant_id='demo', supplier_id=supplier.id, sku_id=sku.id, quantity=100, unit_cost=sku.cost, expected_on=now().date()+timedelta(days=14), note='Демонстрационный заказ; поставщику не отправлен'))
    db.add(Quote(tenant_id='demo', supplier_id=supplier.id, sku_id=sku.id, quantity=100, unit_price=sku.cost, shipping=Decimal(2000), duties=0, tax=0, certification=0, currency='RUB', exchange_rate=1, rate_date=now().date(), source='Синтетическое КП для знакомства с интерфейсом'))
    db.add(Idea(tenant_id='demo', title='Гранола с ягодами без добавленного сахара', concept='Новая вариация завтрака. Сначала проверить спрос и себестоимость.', price=Decimal(550), cost=Decimal(220), fees_pct=Decimal(25), min_margin_pct=Decimal(20), components={'demand_growth':'0.7','competition':'0.5','margin':'0.6','fit':'0.9','social':'0.4','season_risk':'0.2'}))
    db.add(ContentCard(tenant_id='demo', sku_id=sku.id, channel='WB', title=sku.name, description='Демонстрационный черновик. Состав и характеристики требуется заполнить из подтверждённых данных.', facts={}))
    db.add(Review(tenant_id='demo', source_id='demo-review-v03', channel='WB', sku_id=sku.id, text='Хрустящий завтрак, хотелось бы упаковку побольше.', rating=4, safety_flag=False))
    db.add(ImportBatch(tenant_id='demo', stream='demo.bootstrap', source_key='v03', payload_hash='v03', payload={'demo': True}, row_count=0))
    db.commit()
