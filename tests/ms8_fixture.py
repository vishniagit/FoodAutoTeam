"""Local audit fixtures shared by backend tests and browser acceptance."""
from datetime import timedelta
from decimal import Decimal

from apps.api.ads_search_models import MarketplaceAdCluster as Cluster
from apps.api.autopilot_models import AutopilotPolicy
from apps.api.content_quality_models import ContentRequirement
from apps.api.marketplace_analytics_models import MarketplaceStockDay as Stock
from apps.api.marketplace_work_models import (
    MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceJob as Job,
    MarketplaceOffer as Offer, MarketplacePage as Page, MarketplaceStream as Stream,
)
from apps.api.models import SKU, now
from apps.api.price_economics_models import PriceEconomicsPolicy
from apps.api.services import calc_settings
from apps.api.services.content_v2 import REQUIRED
from apps.api.services.card_audit import period_for
from apps.api.workspace_models import ContentCard, MarketplacePriceFloor
from apps.api.workspace_v2_models import WorkspaceSignalRule

TENANT = 'ms8'
ACTOR = {'id': 'local:ms8-head', 'tenant_id': TENANT, 'roles': ['head'], 'demo': False}


def seed(db, count=5, *, fix1=False, catalog_examples=None):
    catalog_examples = catalog_examples or {}
    window = period_for(db, ACTOR, 28)
    yesterday = window.until
    today = yesterday + timedelta(days=1)
    previous_start = window.since - timedelta(days=28)
    providers = ('wb', 'ozon', 'ym') if fix1 else ('wb', 'ozon')
    for provider in providers:
        db.add(Account(id=provider, tenant_id=TENANT, provider=provider, account_key='one',
                       label=provider, secret_ref='unused'))
        db.add(Job(id=f'{provider}-sales', tenant_id=TENANT, account_id=provider,
                   stream_id=f'{provider}-sales', kind='sales', status='done',
                   since=previous_start-timedelta(days=14), until=today, next_attempt_at=now()))
        for kind in ('reviews', 'questions'):
            enabled = not fix1 or provider == 'wb'
            db.add(Stream(tenant_id=TENANT, account_id=provider, kind=kind, enabled=enabled,
                          interval_minutes=60, last_success_at=now() if enabled else None))

    def fact(kind, external, *, provider='wb', day=yesterday, raw=None, amount=None, quantity=None, category=None, ref=''):
        db.add(Fact(tenant_id=TENANT, account_id=provider, kind=kind, source_id=f'{kind}-{external}-{day}-{category}-{ref}',
                    external_sku=external, day=day, raw=raw or {}, amount=amount, quantity=quantity,
                    category=category or kind, payload_hash='fixture', job_id='fixture'))

    def job(provider, payload):
        id = provider + '-catalog'
        db.add(Job(id=id, tenant_id=TENANT, account_id=provider, stream_id=id, kind='catalog', status='done',
                   since=yesterday, until=today, next_attempt_at=now()))
        db.add(Page(tenant_id=TENANT, job_id=id, number=1, request_cursor={}, next_cursor={},
                    payload=payload, payload_hash='fixture'))

    profiles = [
        ('issues', 'Арахис с замечаниями', 'wb', '1'),
        ('clean', 'Арахис без замечаний', 'wb', '2'),
        ('no-ads', 'Арахис без рекламы', 'wb', '3'),
        ('ozon-only', 'Карточка только Ozon', 'ozon', '4'),
        ('no-cost', 'Товар без себестоимости', 'wb', '5'),
    ]
    if fix1:
        profiles.append(('ym-only', 'Карточка только Маркет', 'ym', '6'))
    profiles.extend((f'bulk-{i}', f'Проверочный товар {i}', 'wb', str(i + 7)) for i in range(count - len(profiles)))
    wb_cards = []
    for id, name, provider, external in profiles:
        code, name = catalog_examples.get(id, (id.upper(), name))
        bad = id == 'issues'
        db.add(SKU(id=id, tenant_id=TENANT, code=code, name=name, category='Снеки',
                   stock=0 if fix1 and id == 'no-ads' else 25, price=500,
                   cost=0 if id == 'no-cost' else 100, status='active'))
        db.add(Offer(id=f'{id}-offer', tenant_id=TENANT, account_id=provider, sku_id=id, external_sku=external,
                     product_id=external if provider == 'ozon' else None,
                     article=code, unit_factor=1, confirmed_by='fixture'))
        db.add(PriceEconomicsPolicy(tenant_id=TENANT, sku_id=id, system=provider, enabled=True, fees_pct=15,
                                    ad_pct=5, logistics_per_unit=20, fee_source_ref='fixture', ad_source_ref='fixture',
                                    logistics_source_ref='fixture', cost_source_ref='fixture', effective_from=previous_start))
        if provider == 'wb':
            wb_cards.append({
                'nmID': int(external), 'vendorCode': code if id in catalog_examples else id,
                'subjectName': 'Орехи', 'title': name if id in catalog_examples else 'Арахис',
                'description': '' if bad else 'Арахис ' * 170,
                'photos': [] if bad else [{'big': '/icon-192.png'}] * 5, 'video': '' if bad else 'video',
                'dimensions': {'isValid': not bad},
                'characteristics': [] if bad else [
                    {'name': label, 'value': '1'} for _, _, labels in REQUIRED for label in labels
                ] + [{'name': 'Дата окончания действия сертификата/декларации', 'value': '2099-12-31'}],
            })
            price = 165 if fix1 and id == 'no-ads' else 500
            fact('prices', external, raw={'sizes': [{'price': price}], 'discount': 60 if bad else 0}, amount=200 if bad else price)
        else:
            fact('prices', external, provider='ozon', raw={'price': {'price': 500}}, amount=500)

        for offset in range(9 if bad else 7):
            day = yesterday - timedelta(days=offset)
            in_stock = not bad or offset >= 2
            db.add(Stock(tenant_id=TENANT, account_id=provider, provider=provider, sku_id=id,
                         offer_key=external, day=day, stock_end=2 if in_stock else 0, in_stock=in_stock))
            if in_stock:
                sell = 200 if bad else 500
                fact('sales', external, provider=provider, day=day, amount=Decimal('3000.06') if bad else 500,
                     quantity=30 if bad else 1,
                     raw={'priceWithDisc': sell, 'finishedPrice': 150 if bad else sell}, category='sale')
        stock = 2 if bad else 5 if fix1 and id == 'no-ads' else 45
        fact('stocks', external, provider=provider, amount=0, quantity=stock, category='quantity')
        if bad:
            fact('sales', external, quantity=120, category='return')

        def funnel(since, until, cart, orders):
            return {'period': {'start': str(since), 'end': str(until)}, 'openCount': 500, 'cartCount': cart, 'orderCount': orders}
        if fix1:
            if provider == 'wb':
                offsets = (1, 2) if id == 'no-ads' else (0, 1, 2)
                for offset in offsets:
                    end = yesterday - timedelta(days=offset)
                    fact('funnel', external, day=end, category='week', raw={
                        'selected': funnel(end-timedelta(days=6), end, 90 if bad else 260, 9 if bad else 110),
                        'past': funnel(end-timedelta(days=13), end-timedelta(days=7), 240, 100),
                        'product': {'productRating': 3.1 if bad else 4.9},
                    })
        else:
            fact('funnel', external, provider=provider, category='week', raw={
                'selected': funnel(window.since, yesterday, 90 if bad else 260, 9 if bad else 100),
                'past': funnel(previous_start, window.since - timedelta(days=1), 240, 100),
                'product': {'productRating': 3.1 if bad else 4.9},
            })
        for offset in ((2, 10, 31) if not fix1 or provider == 'wb' else ()):
            day = yesterday - timedelta(days=offset)
            fact('reviews', external, provider=provider, day=day, quantity=2 if bad and offset < 28 else 5, category='review',
                 raw={'text': 'Упаковка повреждена' if bad and offset < 28 else 'Прекрасно',
                      'state': 'none' if bad and offset < 28 else 'published',
                      **({} if bad and offset < 28 else {'answer': {'text': 'Спасибо'}})})
        if bad:
            fact('questions', external, day=yesterday-timedelta(days=12), category='waiting',
                 raw={'text': 'Какой вес?'})
        if id in ('issues', 'clean'):
            spend = Decimal('541.29') if bad else Decimal('35')
            fact('ads', external, quantity=5, amount=spend, raw={'sum_price': 500, 'views': 200, 'clicks': 30})
            phrases = [('хрустящий арахис', 5, 30 if bad else 2, 4),
                       ('жареный орех', 0, 32, 26)] if bad else [('арахис', 5, 2, 4)]
            if fix1 and bad:
                phrases += [('арахис', 5, 4, 4), ('солёный арахис', 5, 4, 4)]
            for index, (phrase, orders, after, before) in enumerate(phrases):
                cluster_spend = {1: 320, 2: 100, 3: 260}.get(index, 35)
                for day, metrics in ((yesterday, after), (yesterday-timedelta(days=28), before)):
                    db.add(Cluster(tenant_id=TENANT, account_id='wb', campaign_id='42', external_sku=external,
                                   day=day, phrase_key=str(index), phrase=phrase, spend=cluster_spend,
                                   metrics={'orders': orders, 'clicks': 30, 'views': 300, 'avgPos': metrics}, job_id='fixture'))
                fact('ads_cluster_bids', external, amount=300, category='42', ref=index, raw={'phrase': phrase})
        db.add(ContentCard(tenant_id=TENANT, sku_id=id, channel={'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}[provider],
                           title='Арахис', description='Описание состава', facts={} if bad else {'Состав': 'Арахис'}))
    job('wb', wb_cards)
    job('ozon', [
        {'sku': 4, 'id': 44, 'name': catalog_examples.get('ozon-only', ('', 'Карточка только Ozon'))[1], 'images': ['/icon-192.png']},
        {'id': 44, 'attributes': [{'id': 4191, 'values': [{'value': 'Описание' * 200}]}],
         'height': 3, 'width': 12, 'depth': 8, 'weight': 90},
        {'sku': 4, 'rating': 55, 'groups': []},
    ])
    db.add(ContentRequirement(tenant_id=TENANT, channel='WB', category='Снеки', enabled=True,
                              required_attributes=['Состав'], allowed_values={'Состав': ['Арахис']}, source_note='Фикстура'))
    if fix1:
        db.add(WorkspaceSignalRule(tenant_id=TENANT, code='S1', mode='observe', config={'days': 24, 'lead_days': 14}))
        db.commit()
        return window
    db.add(MarketplacePriceFloor(tenant_id=TENANT, sku_id='issues', provider='wb', amount=220))
    for kind, settings in [
        ('price', {'price_mode': 'buyer_discount', 'target_buyer_price': '230'}),
        ('promo', {'min_margin_pct': '25'}),
        ('ads_bid', {'ads_bid': {'max_bid': 300, 'target_cpo': '20', 'position_max': 5}}),
    ]:
        db.add(AutopilotPolicy(tenant_id=TENANT, provider='wb', kind=kind, mode='observe', observed_since=now(),
                              settings=settings, creator=ACTOR['id']))
    fact('promos', '', category='calendar', raw={'name': 'Тестовая акция', 'startDateTime': str(previous_start)+'T00:00:00+00:00',
         'endDateTime': str(today+timedelta(days=2))+'T00:00:00+00:00',
         'items': [{'external_sku': '1', 'joined': True, 'seller_price': '130', 'buyer_price': '120'}]})

    db.flush()
    calc_settings.update(db, ACTOR, 0, {'supply.lead_days': 14, 'ads.target_cpo': '20'})
    from apps.api.services import attention_rules
    attention = attention_rules.read(db, ACTOR)
    attention_rules.save(db, ACTOR, attention.model_copy(update={
        'targets': attention_rules.Targets(margin=Decimal('25'))}))
    return window
