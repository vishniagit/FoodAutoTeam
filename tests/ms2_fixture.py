"""Synthetic MS2 facts shared by API and browser checks."""
from datetime import timedelta

from sqlalchemy import select

from apps.api.marketplace_work_models import MarketplaceAccount, MarketplaceFact as Fact, MarketplaceOffer
from apps.api.models import SKU, now
from apps.api.price_economics_models import PriceEconomicsPolicy
from apps.api.report_models import BITS, FactSKUDay
from apps.api.services.marketplace_data_policy import business_day
from apps.api.workspace_models import MarketplacePriceFloor, ProductPolicy
from apps.api.workspace_v2_models import WorkspaceReplyTemplate

LONG_NAME = 'Мармелад фруктовый без сахара с лимоном и апельсином в подарочной коробке'
LONG_REVIEW = ('Вкусный мармелад. ' * 130)[:2000].strip()


def seed(db, tenant='one', sku_id='sku', wb='account', external='42'):
    at = now()
    day = business_day(at)
    sku = db.get(SKU, sku_id)
    sku.name, sku.category, sku.brand, sku.cost = LONG_NAME, 'Мармелад', 'SlimTeam', 40
    db.add_all([
        SKU(id='ms2-second', tenant_id=tenant, code='MS2-2', name='Мармелад с имбирём', category='Мармелад',
            brand='SlimTeam', cost=40, price=100, stock=20, status='active'),
        SKU(id='ms2-unset', tenant_id=tenant, code='MS2-3', name='Чай без настроенного минимума', category='Чай',
            cost=10, price=150, stock=10, status='active'),
    ])
    for identity in (sku_id, 'ms2-second'):
        policy = db.scalar(select(ProductPolicy).where(ProductPolicy.tenant_id == tenant, ProductPolicy.sku_id == identity))
        if not policy:
            policy = ProductPolicy(tenant_id=tenant, sku_id=identity, min_margin_pct=15, max_drr_pct=10)
            db.add(policy)
        policy.price_floor, policy.price_ceiling, policy.max_price_step_pct = 50, 500, 25
        for system in ('wb', 'ozon'):
            db.add(PriceEconomicsPolicy(tenant_id=tenant, sku_id=identity, system=system, fees_pct=10,
                ad_pct=5, logistics_per_unit=10, effective_from=day-timedelta(days=30),
                fee_source_ref='Fixture fee', ad_source_ref='Fixture ads', logistics_source_ref='Fixture logistics',
                cost_source_ref='Fixture cost'))
    # The disabled policies above are still available for explicit evidence
    # tests. Margin tools now use the matching financial facts instead.
    for identity, external_id in ((sku_id, external), ('ms2-second', '44')):
        for provider, account_id in (('wb', wb), ('ozon', 'ms2-ozon')):
            values = dict(revenue=1000, units=10, commission=100, logistics=100, ads=50)
            db.add(FactSKUDay(tenant_id=tenant, provider=provider, account_id=account_id,
                offer=external_id, sku_id=identity, grain='offer', day=day-timedelta(days=1),
                complete_mask=sum(BITS[key] for key in values), **values))
    db.add(MarketplacePriceFloor(tenant_id=tenant, sku_id=sku_id, provider='wb', amount=75))
    ozon = db.scalar(select(MarketplaceAccount).where(MarketplaceAccount.tenant_id == tenant, MarketplaceAccount.provider == 'ozon'))
    if not ozon:
        ozon = MarketplaceAccount(id='ms2-ozon', tenant_id=tenant, provider='ozon', account_key='100',
                                   label='Ozon', secret_ref='env:ozon')
        db.add(ozon)
    wb_offer = db.scalar(select(MarketplaceOffer).where(MarketplaceOffer.tenant_id == tenant,
        MarketplaceOffer.sku_id == sku_id, MarketplaceOffer.account_id == wb, MarketplaceOffer.external_sku == external))
    wb_offer.confirmed_by, wb_offer.unit_factor = 'fixture', 1
    db.add_all([
        MarketplaceOffer(tenant_id=tenant, account_id=wb, external_sku='44', article='MS2-2', sku_id='ms2-second',
                         unit_factor=1, confirmed_by='fixture'),
        MarketplaceOffer(tenant_id=tenant, account_id=wb, external_sku='45', article='MS2-3', sku_id='ms2-unset',
                         unit_factor=1, confirmed_by='fixture'),
        MarketplaceOffer(tenant_id=tenant, account_id=ozon.id, external_sku='403', article='MS2-2', sku_id='ms2-second',
                         unit_factor=1, confirmed_by='fixture'),
    ])

    def add(identity, kind, sku, raw, *, account=wb, offset=0, category='', amount=None, quantity=None, source=None):
        db.add(Fact(id=identity, tenant_id=tenant, account_id=account, kind=kind, source_id=source or identity,
                    external_sku=sku, day=day-timedelta(days=offset), category=category, raw=raw,
                    amount=amount, quantity=quantity, payload_hash=identity, job_id='ms2-fixture'))
    original = db.scalar(select(Fact).where(Fact.tenant_id == tenant, Fact.account_id == wb, Fact.kind == 'prices', Fact.external_sku == external))
    wb_price = {'discount': 0, 'sizes': [{'price': 100, 'discountedPrice': 100}]}
    if original:
        original.raw, original.amount, original.day, original.updated_at = wb_price, 100, day, at
    else:
        add('ms2-price', 'prices', external, wb_price, amount=100, category='price')
    add('ms2-price-no-floor', 'prices', '45', {'discount': 0, 'sizes': [{'price': 150}]}, amount=150, category='price')
    add('ms2-ozon-price', 'prices', '403', {'price': {'price': '100.00'}, 'product_id': 2003},
        account=ozon.id, category='price', amount=100)
    add('ms2-sale-old', 'sales', external, {'priceWithDisc': '100', 'finishedPrice': '95'}, offset=2, category='sale', amount=100)
    add('ms2-sale-new', 'sales', external, {'priceWithDisc': '100', 'finishedPrice': '80'}, offset=1, category='sale', amount=100)
    calendar = {'startDateTime': (at-timedelta(days=1)).isoformat(), 'endDateTime': (at+timedelta(days=7)).isoformat()}
    add('ms2-promo-wb', 'promos', '', {**calendar, 'name': 'Скидки к празднику', 'type': 'regular',
        'items': [{'external_sku': external, 'seller_price': '100.00', 'buyer_price': '90.00', 'joined': False},
                  {'external_sku': '44', 'seller_price': '60.00', 'joined': True}]}, source='520')
    add('ms2-promo-ozon', 'promos', '', {**calendar, 'name': 'Промокод для покупателей', 'type': 'promocode',
        'items': [{'external_sku': '403', 'seller_price': '60.00', 'joined': True, 'product_id': 2003}]},
        account=ozon.id, source='521')

    for i, txt, rating, attached, offset in (
        (1, LONG_REVIEW, 5, True, 4), (2, 'Довольна вкусным мармеладом', 5, True, 3),
        (3, 'Вкусный мармелад, но была аллергия', 5, True, 2),
        (4, 'Вкусный мармелад без фото', 4, False, 1), (5, 'Вкусный мармелад', 2, True, 1),
        (6, 'Вкусный мармелад', 5, True, 35),
    ):
        add(f'ms2-review-{i}', 'reviews', external, {'text': txt, 'answer': None, 'buyer_first_name': 'Анна',
            'photoLinks': ['fixture'] if attached else []}, category='review', offset=offset, quantity=rating)
    add('ms2-question', 'questions', external, {'text': 'У вас есть с лимоном?', 'answer': None}, category='waiting')

    db.add_all([
        WorkspaceReplyTemplate(tenant_id=tenant, code='ms2_photo', title='Благодарность за фото',
            text='Здравствуйте, {имя}! Спасибо за фото. {товар} всегда приятно видеть на вашем столе.\n---\n{имя}, благодарим за снимок товара {товар}!',
            active=True),
        WorkspaceReplyTemplate(tenant_id=tenant, code='ms2_general', title='Общий ответ',
            text='Спасибо за обращение о товаре {товар}!', active=True),
    ])


def reply_settings(sku='sku'):
    return {'max_step_pct': '5', 'reply_triggers': [
        {'template_code': 'ms2_photo', 'kind': 'review', 'min_rating': 5, 'max_rating': 5,
         'words': ['мармелад'], 'media': 'photo', 'sku_ids': [sku], 'brand': 'slimteam', 'category': 'Мармелад'},
        {'template_code': 'ms2_general', 'kind': 'review', 'min_rating': 4, 'stop_words': ['аллергию']},
        {'template_code': 'ms2_general', 'kind': 'question'},
    ]}


def discount_settings(**overrides):
    return {'max_step_pct': '10', 'price_mode': 'buyer_discount', 'target_buyer_price': '88', **overrides}
