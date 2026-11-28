"""Synthetic values shaped like the locally supplied WB, Ozon and Market rows."""
from datetime import timedelta

from apps.api.food_models import FoodSpecification
from apps.api.marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job
from apps.api.marketplace_work_models import MarketplaceOffer as Offer, MarketplacePage as Page
from apps.api.models import SKU, now
from apps.api.site_models import SiteProduct, SiteProductCategory


def seed_site(db, tenant='site', *, publish=True):
    at = now()
    day = at.date()
    sku = f'{tenant}-sku'
    db.add_all([
        SKU(id=sku, tenant_id=tenant, name='Гранола тестовая', code='Granola-01', category='Завтраки',
            stock=999, price=100, cost=20, status='active'),
        SKU(id=f'{tenant}-archived', tenant_id=tenant, name='Архивный товар', code='Archive',
            category='Завтраки', stock=1, price=123, cost=11, status='archived'),
        FoodSpecification(tenant_id=tenant, sku_id=sku, facts_confirmed=True, ingredients='Овёс, яблоко', protein_g=8),
        SiteProduct(tenant_id=tenant, sku_id=f'{tenant}-archived', published=True, updated_by='fixture'),
    ])
    if publish:
        db.add(SiteProduct(tenant_id=tenant, sku_id=sku, published=True, slug='granola', updated_by='fixture'))
    db.add(SiteProductCategory(tenant_id=tenant, sku_id=sku, category_id='breakfast'))
    catalog = {
        'wb': ('123456', [{'nmID': 123456, 'vendorCode': 'granola', 'title': 'Чужое название WB', 'description': 'Мягкий вкус\nХрустящие хлопья',
            'photos': [{'c516x688': 'https://basket-01.wbbasket.ru/granola.jpg'}],
            'characteristics': [{'name': name, 'value': value} for name, value in (
                ('Состав', ['Не приоритет']), ('Вкус', ['Яблоко']), ('Пищевая ценность белки', 1),
                ('Энергетическая ценность калории (на 100 гр.)', '360 ккал'), ('Вес товара без упаковки (г)', 250),
                ('Срок годности', '90 дней'), ('Ставка НДС', 'служебное'), ('ТНВЭД', 'не отдавать'))]}]),
        'ozon': ('876543', [
            {'id': 999, 'sku': 876543, 'name': 'Название Ozon', 'offer_id': 'o-01',
             'primary_image': ['https://cdn1.ozone.ru/granola.jpg']},
            {'id': 999, 'sku': 876543, 'attributes': [
                {'id': 4191, 'values': [{'value': 'Текст Ozon'}]}, {'id': 7585, 'values': [{'value': '5,5'}]}]}]),
        'ym': ('m-01', [{'offer': {'offerId': 'm-01', 'pictures': ['https://avatars.mds.yandex.net/granola.jpg']},
            'mapping': {'marketSku': 456789, 'marketModelId': 43321},
            'showcaseUrls': [{'showcaseType': 'consumer', 'showcaseUrl': 'https://market.yandex.ru/card/granola/43321?businessId=444'}]}]),
    }
    prices = {
        'wb': {'sizes': [{'price': 210, 'discountedPrice': 200, 'clubDiscountedPrice': 77}]},
        'ozon': {'price': {'marketing_seller_price': 233.5, 'price': 240, 'old_price': 280, 'retail_price': 111}},
        'ym': {'price': {'value': 220, 'discountBase': 250, 'currencyId': 'RUR'}},
    }
    for provider, (external, payload) in catalog.items():
        account, job = f'{tenant}-{provider}', f'{tenant}-{provider}-catalog'
        db.add_all([Account(id=account, tenant_id=tenant, provider=provider, account_key='fixture', label=provider, secret_ref='unused'),
                    Offer(id=f'{account}-offer', tenant_id=tenant, account_id=account, external_sku=external, sku_id=sku),
                    Job(id=job, tenant_id=tenant, account_id=account, stream_id='catalog', kind='catalog', status='done',
                        since=day, until=day, next_attempt_at=at),
                    Page(tenant_id=tenant, job_id=job, number=1, request_cursor={}, next_cursor={}, payload_hash='fixture', payload=payload)])
        common = dict(tenant_id=tenant, account_id=account, external_sku=external, day=day, payload_hash='fixture', job_id=job)
        db.add(Fact(**common, id=f'{account}-price', source_id='price', kind='prices', category='price',
                    raw=prices[provider], amount=0, updated_at=at - timedelta(days=4) if provider == 'ym' else at))
        for index, units in enumerate({'wb': [0], 'ozon': [2, 3], 'ym': [25]}[provider]):
            db.add(Fact(**common, source_id=f'stock-{index}', kind='stocks', category='available_stock_count' if provider == 'ozon' else 'quantity',
                        warehouse=f'Склад {index}', quantity=units, raw={'stock_defect_stock_count': 999}))
    reviews = [
        ('review-ok', {'text': 'Очень вкусно', 'pros': 'Удобно', 'buyer_first_name': 'ЧастноеИмя'}),
        ('review-phone', {'text': 'Телефон +7 (900) 123-45-67'}),
        ('review-name', {'text': 'Я ЧастноеИмя', 'buyer_first_name': 'ЧастноеИмя'}),
        ('review-mail', {'text': 'Личный адрес test@example.org'}),
        ('review-link', {'text': 'https://example.org'}),
    ]
    for identity, raw in reviews:
        db.add(Fact(tenant_id=tenant, id=f'{tenant}-{identity}', source_id=identity, account_id=f'{tenant}-wb',
                    external_sku='123456', day=day, kind='reviews', category='rated', quantity=5, raw=raw,
                    payload_hash='fixture', job_id='reviews'))
