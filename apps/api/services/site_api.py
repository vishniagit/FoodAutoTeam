"""Read-only, tenant-scoped projection of the existing marketplace snapshots."""
import base64
import re
from html import unescape
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import and_, func, select
from sqlalchemy.orm import defer

from ..food_models import FoodSpecification
from ..marketing_models import ShortLink
from ..marketplace_work_models import MarketplaceAccount as Account, MarketplaceFact as Fact, MarketplaceOffer as Offer
from ..models import SKU, now
from ..published_media_models import PublishedMedia
from ..site_models import ProductTag, ProductTagAssignment, SiteCategory, SiteHiddenReview, SiteProduct, SiteProductCategory, SiteProfile
from . import calc_settings, content_v2, marketing_links, product_names, published_media
from .marketplace_work import instant

PROVIDERS = {'wb': 'Wildberries', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
# Each registry entry carries the display label and whether a browser key can use it.
SCOPE_RULES = {'catalog': ('Каталог', True), 'prices': ('Цены', True), 'availability': ('Наличие', True),
               'reviews': ('Отзывы', True), 'stock': ('Остатки на площадках', False),
               'nomenclature': ('Номенклатура', False), 'fulfillment': ('Остатки фулфилмента (склад 1С)', False)}
SCOPES = {scope: rule[0] for scope, rule in SCOPE_RULES.items()}
BROWSER_SCOPES = {scope for scope, rule in SCOPE_RULES.items() if rule[1]}
INITIAL_CATEGORIES = dict(zip(
    ('gluten-free', 'sweets', 'protein', 'drinks', 'breakfast', 'snacks'),
    ('Без глютена', 'Сладости', 'Белковые продукты', 'Напитки', 'Завтраки', 'Снеки'), strict=True))
INITIAL_FACTS = ['Состав', 'Вкус', 'Вес товара без упаковки (г)', 'Срок годности', 'Страна производства', 'КБЖУ']
WB_FIELDS = {'composition': 'Состав', 'weight_g': 'Вес товара без упаковки (г)', 'shelf_life': 'Срок годности',
             'kcal': 'Энергетическая ценность калории (на 100 гр.)', 'protein_g': 'Пищевая ценность белки',
             'fat_g': 'Пищевая ценность жиры', 'carbs_g': 'Пищевая ценность углеводы'}
OZON_FIELDS = {'composition': 8050, 'shelf_life': 7578, 'kcal': 7609, 'protein_g': 7584, 'fat_g': 7585, 'carbs_g': 7586}
FOOD_FIELDS = {'composition': 'ingredients', 'weight_g': 'net_weight_g', 'shelf_life': 'shelf_life_days',
               'kcal': 'energy_kcal', 'protein_g': 'protein_g', 'fat_g': 'fat_g', 'carbs_g': 'carbs_g'}
NUTRITION = ('kcal', 'protein_g', 'fat_g', 'carbs_g')
STOCK_CATEGORIES = ('quantity', 'available_stock_count', 'availability_unknown')
BRAND_HOSTS = {'wb': ('wildberries.ru', 'www.wildberries.ru'), 'ozon': ('ozon.ru', 'www.ozon.ru'),
               'ym': ('market.yandex.ru',)}
PRICE_NOTE = 'Цена продавца. На площадке покупатель может увидеть цену ниже за счёт скидок площадки'
RATING_NOTE = 'по отзывам, загруженным платформой; на площадке может отличаться'
SITE_LINK_LABEL = 'Сайт'
SOURCE_TRACKING_PROVIDERS = ('wb', 'ozon')
HTML = re.compile(r'<\s*(?:/?[a-zA-Z]|[!?])[^>]*>')
CONTACT = re.compile(r'https?\s*:|www\.|(?:[\w-]+\.)+(?:ru|рф|com|net|org|io|me|su|by|kz)\b|\S+@\S+|(?<!\w)@\w{2,}|(?<!\d)(?:\+?\d[\s().-]*){7,}|\b(?:телефон|тел\.|whatsapp|ватсап|telegram|телеграм)\b|\bменя зовут\b', re.I)
PRIVATE_FACT = re.compile(r'ндс|тн\s*вэд|код|артикул|сертификат|деклараци|маркировк|себестоимост|марж|финанс|выплат|продаж|заказ|реклам|поставщик|покупател|сотрудник|телефон|адрес|налог|комисси|закуп|выручк|прибыл|стоимост|оплат|плат[её]ж|расход|наценк|идентификатор|\b(?:id|sku|tax|vat|cost|margin|sales|order|buyer|barcode|supplier|customer)\b', re.I)
NUMBER = re.compile(r'^\s*(\d+(?:[.,]\d+)?)\s*(?:г|гр\.?|g|ккал|kcal)?\s*$', re.I)


class SiteError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def plain(value, limit=12000):
    if not isinstance(value, str) or HTML.search(value):
        return None
    return value.strip()[:limit] or None


def safe_url(value, hosts=()):
    if not isinstance(value, str) or len(value) > 1500 or any(c.isspace() or c == '\\' for c in value):
        return None
    try:
        part = urlsplit(value)
        if part.scheme == 'https' and part.hostname and not (part.username or part.password or part.query or part.fragment):
            if not hosts or (part.hostname in hosts and part.port in (None, 443)):
                return value
    except ValueError:
        pass
    return None


def sequence(value):
    return value if isinstance(value, list) else [value] if value is not None else []


def scalar_text(value, limit=4000):
    values = [plain(str(v), limit) for v in sequence(value)
              if isinstance(v, (str, Decimal, int, float)) and not isinstance(v, bool)]
    return (', '.join(filter(None, values))[:limit] or None)


def numeric(value):
    if isinstance(value, list):
        value = value[0] if value else None
    match = NUMBER.fullmatch(str(value))
    if match:
        try:
            number = Decimal(match[1].replace(',', '.'))
            if number < 1_000_000_000_000:
                return float(round(number, 2))
        except InvalidOperation:
            pass
    return None


def catalog_cards(db, tenant):
    cards = {}
    for (account, external), (row, updated) in content_v2.latest_cards(db, tenant).items():
        cards[(account, external)] = (row, {}, updated)
    for account, updated, rows in content_v2.latest_rows(db, tenant, 'ozon'):
        attributes = {str(row['id']): row for row in rows if row.get('id') and 'attributes' in row}
        for row in rows:
            if row.get('sku') and 'attributes' not in row and 'groups' not in row and not row.get('is_archived'):
                cards[(account.id, str(row['sku']))] = (row, attributes.get(str(row.get('id')), {}), updated)
    for account, updated, rows in content_v2.latest_rows(db, tenant, 'ym'):
        for row in rows:
            if external := (row.get('offer') or {}).get('offerId'):
                cards[(account.id, str(external))] = (row, {}, updated)
    return cards


def card_key(offer):
    return offer.account_id, offer.external_sku


def attributes(wb, ozon):
    values = {item['name'].strip(): item.get('value') for item in wb.get('characteristics') or []
              if isinstance(item, dict) and isinstance(item.get('name'), str)}
    oz = {str(item.get('id')): [v.get('value') for v in item.get('values') or [] if isinstance(v, dict)]
          for item in ozon.get('attributes') or [] if isinstance(item, dict)}
    return values, oz


def unique_photos(values):
    return list({photo['url']: photo for photo in reversed(values)}.values())[::-1]


def card_photos(provider, row, extra=None):
    if provider == 'wb':
        output = []
        for item in row.get('photos') or []:
            if not isinstance(item, dict):
                continue
            url = safe_url(item.get('big')) or safe_url(item.get('c516x688'))
            if url:
                output.append({'url': url, **({'width': 516, 'height': 688} if url == item.get('c516x688') else {})})
        return unique_photos(output)
    candidates = (sequence(row.get('primary_image')) + sequence(row.get('images')) if provider == 'ozon'
                  else sequence((row.get('offer') or {}).get('pictures')))
    if provider == 'ozon' and extra:
        candidates += sequence(extra.get('primary_image')) + sequence(extra.get('images'))
    return unique_photos([{'url': url} for value in candidates if (url := safe_url(value))])


def card_url(provider, external, row):
    if provider in ('wb', 'ozon') and re.fullmatch(r'[0-9]{1,24}', external):
        return (f'https://www.wildberries.ru/catalog/{external}/detail.aspx' if provider == 'wb'
                else f'https://www.ozon.ru/product/{external}/')
    if provider == 'ym':
        for item in row.get('showcaseUrls') or []:
            if isinstance(item, dict):
                try:
                    part = urlsplit(str(item.get('showcaseUrl') or ''))
                except ValueError:
                    continue
                canonical = urlunsplit((part.scheme, part.netloc, part.path, '', ''))
                url = safe_url(canonical, BRAND_HOSTS['ym'])
                if url and re.fullmatch(r'/card/[^/]+/[0-9]+/?', part.path):
                    return url
        mapping = row.get('mapping') or {}
        sku = str(mapping.get('marketSku') or '')
        if re.fullmatch(r'[0-9]{1,24}', sku):
            return f'https://market.yandex.ru/card/tovar/{sku}'
    return None


def money(provider, fact):
    raw = fact.raw
    if provider == 'wb':
        sizes = raw.get('sizes') or []
        price = sizes[0] if sizes else {}
        current, old = price.get('discountedPrice'), price.get('price')
        currency = raw.get('currencyIsoCode4217')
    elif provider == 'ozon':
        price = raw.get('price') or {}
        current, old = price.get('marketing_seller_price') or price.get('price'), price.get('old_price')
        currency = price.get('currency_code')
    else:
        price = raw.get('price') or {}
        current, old = price.get('value'), price.get('discountBase')
        currency = price.get('currencyId')
    if currency not in (None, '', 'RUB', 'RUR'):
        return None
    current, old = numeric(current), numeric(old)
    if current is None or current <= 0:
        return None
    old = old if old and old > 0 else None
    return {'provider': provider, 'price': current, 'old_price': old,
            'discount_pct': round((1 - current / old) * 100, 2) if old and old > current else None,
            'updated_at': instant(fact.updated_at).isoformat(), 'note': PRICE_NOTE}


def defaults(tenant):
    links = {'wb': 'https://www.wildberries.ru/brands/311637785-slim-team'} if tenant == published_media.public_tenant() else {}
    return {'brand': 'SlimTeam' if tenant == published_media.public_tenant() else '', 'links': links,
            'facts': INITIAL_FACTS, 'version': 0}


def profile(db, tenant):
    row = db.get(SiteProfile, tenant)
    if row is None:
        return defaults(tenant)
    return {field: getattr(row, field) for field in ('brand', 'links', 'facts', 'version')}


def category_rows(db, tenant):
    return list(db.scalars(select(SiteCategory).where(SiteCategory.tenant_id == tenant)
                           .order_by(SiteCategory.sort, SiteCategory.slug)))


def categories(db, tenant):
    rows = category_rows(db, tenant)
    initial = {slug: {'slug': slug, 'name': name, 'sort': index, 'hidden': False, 'version': 0}
               for index, (slug, name) in enumerate(INITIAL_CATEGORIES.items())}
    result = {**initial, **{r.id: {k: getattr(r, k) for k in ('slug', 'name', 'sort', 'hidden', 'version')} for r in rows}}
    return dict(sorted(result.items(), key=lambda item: (item[1]['sort'], item[1]['slug'])))


def deadline(fact, days):
    # The fact day is the source snapshot's Moscow day, updated_at is its load time.
    return instant(fact.updated_at) + timedelta(days=days)


class Catalog:
    def __init__(self, db, tenant, scopes, *, private=False, sku_ids=None, shop=False, include_components=False,
                 cache_minutes=None):
        self.db, self.tenant, self.scopes = db, tenant, set(scopes)
        self.shop = shop
        self.at = now()
        self.profile = profile(db, tenant)
        self.categories = categories(db, tenant)
        sku, pub = SKU, SiteProduct
        condition = and_(pub.tenant_id == sku.tenant_id, pub.sku_id == sku.id)
        query = select(sku, pub).where(sku.tenant_id == tenant)
        if not include_components:
            query = query.where(sku.is_component.is_(False))
        if private:
            query = query.outerjoin(pub, condition)
        else:
            query = query.join(pub, condition).where(pub.published.is_(True), sku.status != 'archived')
        if sku_ids is not None:
            query = query.where(sku.id.in_(sku_ids))
        self.rows = list(db.execute(query.order_by(func.coalesce(pub.sort, 0), func.coalesce(pub.slug, sku.code), sku.id)))
        ids = [product.id for product, _ in self.rows]
        self.updated = max((instant(value) for product, row in self.rows
                            for value in (product.updated_at, row.updated_at if row else None) if value), default=None)
        self.touch(db.scalar(select(func.max(SiteProduct.updated_at)).where(SiteProduct.tenant_id == tenant)))
        saved_profile = db.get(SiteProfile, tenant)
        if saved_profile:
            self.touch(saved_profile.updated_at)
        self.category_changed = {}
        for row in category_rows(db, tenant):
            self.category_changed[row.id] = row.updated_at
            self.touch(row.updated_at)
        if cache_minutes is None:
            cache_minutes = calc_settings.get(db, tenant, 'site.cache_minutes')
        self.deadline = self.at + timedelta(minutes=cache_minutes)
        self.offers = defaultdict(lambda: defaultdict(list))
        self.cards = catalog_cards(db, tenant) if ids else {}
        self.facts = defaultdict(list)
        self.price_changed = {}
        self.orders = {}
        self.hidden_reviews = {}
        self.specs = {}
        self.tag_rows = defaultdict(list)
        self.product_categories = defaultdict(list)
        self.media = {}
        self.short_links = {}
        if not ids:
            return
        entries = list(db.execute(select(Offer, Account.provider).join(Account, and_(
            Account.id == Offer.account_id, Account.tenant_id == Offer.tenant_id)).where(
            Offer.tenant_id == tenant, Offer.sku_id.in_(ids), Account.provider.in_(PROVIDERS))))
        for entry, provider in entries:
            self.offers[entry.sku_id][provider].append(entry)
        self.load_facts(entries)
        self.specs = {r.sku_id: r for r in db.scalars(select(FoodSpecification).where(FoodSpecification.tenant_id == tenant,
                      FoodSpecification.sku_id.in_(ids), FoodSpecification.facts_confirmed.is_(True)))}
        for row in self.specs.values():
            self.touch(row.updated_at)
        for sku_id, category_id in db.execute(select(SiteProductCategory.sku_id, SiteProductCategory.category_id)
                .where(SiteProductCategory.tenant_id == tenant, SiteProductCategory.sku_id.in_(ids))):
            self.product_categories[sku_id].append(category_id)
        for sku_id, tag in db.execute(select(ProductTagAssignment.sku_id, ProductTag).join(ProductTag, and_(
                ProductTag.id == ProductTagAssignment.tag_id, ProductTag.tenant_id == ProductTagAssignment.tenant_id))
                .where(ProductTagAssignment.tenant_id == tenant, ProductTagAssignment.sku_id.in_(ids))
                .order_by(ProductTag.sort, ProductTag.slug)):
            self.tag_rows[sku_id].append(tag)
            self.touch(tag.updated_at)
        if tenant == published_media.public_tenant() and published_media.base_url():
            media = select(PublishedMedia).options(defer(PublishedMedia.data)).where(
                PublishedMedia.tenant_id == tenant, PublishedMedia.revoked_at.is_(None))
            self.media = {published_media.url(r): {'url': published_media.url(r), 'width': r.width, 'height': r.height}
                          for r in db.scalars(media)}
        if calc_settings.get(db, tenant, 'site.track_clicks'):
            rows = db.scalars(select(ShortLink).where(ShortLink.tenant_id == tenant, ShortLink.sku_id.in_(ids),
                ShortLink.label == SITE_LINK_LABEL, ShortLink.active.is_(True), ShortLink.placement_id.is_(None),
                ShortLink.auto.is_(False)).order_by(ShortLink.created_at, ShortLink.id))
            self.short_links = {(r.sku_id, r.provider, r.target_url): r for r in rows}

    def touch(self, value):
        if value and (self.updated is None or instant(value) > self.updated):
            self.updated = instant(value)

    def load_facts(self, entries):
        db, tenant = self.db, self.tenant
        self.show_prices = 'prices' in self.scopes and (self.shop or calc_settings.get(db, tenant, 'site.show_prices'))
        self.show_availability = 'availability' in self.scopes and calc_settings.get(db, tenant, 'site.show_availability')
        self.show_rating = 'reviews' in self.scopes and calc_settings.get(db, tenant, 'site.show_rating')
        self.low_stock = calc_settings.get(db, tenant, 'site.low_stock_units')
        self.min_rating = calc_settings.get(db, tenant, 'site.review_min_rating')
        if not entries:
            return
        day = self.at.astimezone(marketing_links.MOSCOW).date()
        join = and_(Offer.account_id == Fact.account_id, Offer.external_sku == Fact.external_sku, Offer.tenant_id == Fact.tenant_id)
        offers = select(Fact.account_id, Fact.external_sku).join(Offer, join).where(
            Fact.tenant_id == tenant, Offer.sku_id.in_({o.sku_id for o, _ in entries}))
        self.orders = dict(((a, sku), count) for a, sku, count in db.execute(
            offers.add_columns(func.count()).where(Fact.kind == 'orders', Fact.category.notin_(('cancelled', 'canceled')),
                Fact.day >= day - timedelta(days=29), Fact.day <= day).group_by(Fact.account_id, Fact.external_sku)))
        conditions = []
        if self.show_prices:
            conditions.append(and_(Fact.kind == 'prices', Fact.updated_at >= self.at - timedelta(days=3)))
            if self.shop:
                # Record when a price disappeared from the rolling freshness window.
                self.price_changed = {(account, sku): updated for account, sku, updated in db.execute(
                    offers.add_columns(func.max(Fact.updated_at)).where(Fact.kind == 'prices')
                          .group_by(Fact.account_id, Fact.external_sku))}
        if self.show_availability or 'stock' in self.scopes:
            conditions.append(and_(Fact.kind == 'stocks', Fact.category.in_(STOCK_CATEGORIES),
                                   Fact.day >= day - timedelta(days=2), Fact.day <= day))
        if 'reviews' in self.scopes:
            conditions.append(Fact.kind == 'reviews')
            self.hidden_reviews = {r.review_id: r for r in db.scalars(select(SiteHiddenReview).where(
                SiteHiddenReview.tenant_id == tenant))}
        if conditions:
            from sqlalchemy import or_
            rows = db.scalars(select(Fact).join(Offer, join).where(
                Fact.tenant_id == tenant, Offer.sku_id.in_({o.sku_id for o, _ in entries}), or_(*conditions))
                .order_by(Fact.day.desc(), Fact.updated_at.desc(), Fact.id))
            for fact in rows:
                self.facts[(fact.account_id, fact.external_sku, fact.kind)].append(fact)

    def selected_cards(self, product, saved):
        choices = self.offers[product.id]
        selected = saved.main_cards if saved else {}
        return {provider: min(choices[provider], key=lambda offer: (
            offer.id != selected.get(provider), -self.orders.get(card_key(offer), 0), offer.external_sku, offer.id))
            for provider in PROVIDERS if choices.get(provider)}

    def slug(self, product, saved):
        return (saved.slug if saved else None) or product.code

    def title(self, product, saved):
        return (saved.title if saved else None) or product_names.display(plain(product.name, 300))

    def visible_categories(self, product):
        ids = set(self.product_categories[product.id])
        return [{'slug': row['slug'], 'name': row['name']} for identity, row in self.categories.items()
                if identity in ids and not row['hidden']]

    def visible_tags(self, product):
        return [{'slug': r.slug, 'name': r.name} for r in self.tag_rows[product.id] if r.on_site and not r.hidden]

    def photos_for(self, product):
        return unique_photos([photo for provider, choices in self.offers[product.id].items() for offer in choices
                              for photo in card_photos(provider, *self.cards.get(card_key(offer), ({}, {}, None))[:2])]
                             + list(self.media.values()))

    def card_data(self, selected):
        result = {}
        for provider, offer in selected.items():
            row, extra, updated = self.cards.get(card_key(offer), ({}, {}, None))
            self.touch(updated)
            result[provider] = (row, extra)
        return result

    def product(self, product, saved):
        selected = self.selected_cards(product, saved)
        data = self.card_data(selected)
        wb = data.get('wb', ({}, {}))[0]
        ozon, oz_attributes = data.get('ozon', ({}, {}))
        wb_values, oz = attributes(wb, oz_attributes)
        description = next(((text, label) for value, label in (
            (saved.description if saved else None, 'Настройки витрины магазина'), (wb.get('description'), 'Карточка Wildberries'),
            (ozon.get('description') or scalar_text(oz.get(str(content_v2.OZON_DESCRIPTION))), 'Карточка Ozon'))
            if (text := plain(value))), (None, 'Нет описания'))
        photos_by_url = {photo['url']: photo for photo in self.photos_for(product)} if saved and saved.photos else {}
        photos = [photos_by_url[url] for url in saved.photos if url in photos_by_url] if saved else []
        if not photos:
            photos = next((photos for provider in PROVIDERS if (photos := card_photos(provider, *data.get(provider, ({}, {}))))), [])
        food = self.specs.get(product.id)
        fields = {}
        for key, attribute in WB_FIELDS.items():
            food_value = getattr(food, FOOD_FIELDS[key], None)
            if key == 'shelf_life' and food_value is not None:
                food_value = f'{food_value} дн.'
            normalize = scalar_text if key in ('composition', 'shelf_life') else numeric
            fields[key] = next((parsed for value in (food_value, wb_values.get(attribute), oz.get(str(OZON_FIELDS.get(key))))
                                if (parsed := normalize(value)) is not None), None)
        links = []
        for provider, offer in selected.items():
            url = card_url(provider, offer.external_sku, data[provider][0])
            if url:
                link = self.short_links.get((product.id, provider, url))
                base = marketing_links.link_base('')
                links.append({'provider': provider, 'name': PROVIDERS[provider],
                              'url': marketing_links.link_url(base, link) if link and base else url})
        nutrition = {key: fields.pop(key) for key in NUTRITION}
        output = {'slug': self.slug(product, saved), 'code': product.code, 'title': self.title(product, saved),
                  'subtitle': saved.subtitle if saved else None, 'description': description[0],
                  'categories': self.visible_categories(product), 'tags': self.visible_tags(product), 'photos': photos,
                  **fields, 'nutrition': nutrition, 'facts': self.product_facts(wb_values, fields, nutrition), 'links': links}
        self.commerce(output, product, selected)
        if self.show_rating:
            rating = self.rating(product)
            if rating:
                output['rating'] = rating
        return output, description[1]

    def product_facts(self, values, fields, nutrition):
        extracted = {WB_FIELDS[key]: scalar_text(value) for key, value in fields.items()}
        labels = dict(zip(NUTRITION, ('ккал', 'белки, г', 'жиры, г', 'углеводы, г'), strict=True))
        extracted['КБЖУ'] = '; '.join(f'{labels[key]} {value:g}' for key, value in nutrition.items() if value is not None)
        return [{'name': name, 'value': value} for name in self.profile['facts'] if not PRIVATE_FACT.search(name)
                if (value := extracted.get(name) or scalar_text(values.get(name)))]

    def commerce(self, output, product, selected):
        prices, availability, stock = [], [], []
        for provider, offer in selected.items():
            key = card_key(offer)
            if rows := self.facts[key + ('prices',)]:
                fact = rows[0]
                if price := money(provider, fact):
                    prices.append(price)
                    self.touch(fact.updated_at)
                    self.deadline = min(self.deadline, deadline(fact, 3))
            rows = [r for candidate in self.offers[product.id][provider]
                    for r in self.facts[card_key(candidate) + ('stocks',)]]
            if rows:
                day = max(r.day for r in rows)
                snapshot = [r for r in rows if r.day == day]
                expiry = min(deadline(r, 2) for r in snapshot)
                if expiry <= self.at or any(r.quantity is None for r in snapshot):
                    continue
                quantity = sum(r.quantity for r in snapshot)
                self.deadline = min(self.deadline, expiry)
                self.touch(max(instant(r.updated_at) for r in snapshot))
                stock.append({'provider': provider, 'quantity': quantity})
                availability.append({'provider': provider,
                                     'level': 'none' if not quantity else 'low' if quantity <= self.low_stock else 'available'})
        if self.show_prices:
            output['prices'] = prices
        if self.show_availability:
            output['availability'] = availability
        if 'stock' in self.scopes:
            output['stock'] = stock

    def rating(self, product):
        for provider in PROVIDERS:
            values = [row.quantity for offer in self.offers[product.id].get(provider, [])
                      for row in self.facts[card_key(offer) + ('reviews',)] if row.quantity and 1 <= row.quantity <= 5]
            if values:
                return {'provider': provider, 'value': round(sum(values) / len(values), 2), 'count': len(values), 'note': RATING_NOTE}
        return None

    def reviews(self, *, product=None, provider=None, include_hidden=False):
        reviews = []
        for sku, saved in self.rows:
            if not saved or not saved.published or sku.status == 'archived' or (product and product not in (sku.code, self.slug(sku, saved))):
                continue
            for source, offers in self.offers[sku.id].items():
                if provider and source != provider:
                    continue
                for offer in offers:
                    for fact in self.facts[card_key(offer) + ('reviews',)]:
                        visibility = self.hidden_reviews.get(fact.id)
                        hidden = bool(visibility and visibility.hidden)
                        if hidden and not include_hidden:
                            continue
                        content = self.review_content(source, fact)
                        if content is None:
                            continue
                        reviews.append((fact.id, hidden, visibility.version if visibility else 0, {
                            **content, 'product': {'slug': self.slug(sku, saved), 'title': self.title(sku, saved)}}))
                        self.touch(fact.updated_at)
        return sorted(reviews, key=lambda row: (row[3]['date'], row[0]), reverse=True)

    def review_content(self, provider, fact):
        if not fact.quantity or not self.min_rating <= fact.quantity <= 5:
            return None
        raw = fact.raw
        description = raw.get('description')
        source = description if provider == 'ym' and isinstance(description, dict) else raw
        values = {field: plain(source.get(field), 10000) for field in ('text', 'pros', 'cons')}
        values['text'] = values['text'] or plain(source.get('comment'), 10000)
        if not any(values.values()):
            return None
        names = [str(raw.get(field) or '').strip() for field in ('userName', 'buyer_first_name', 'authorName', 'buyerName')]
        for container in ('author', 'buyer', 'user'):
            details = raw.get(container)
            if isinstance(details, dict):
                names.extend(str(details.get(field) or '').strip() for field in ('firstName', 'lastName', 'name'))
        for value in filter(None, values.values()):
            text = unescape(value)
            if CONTACT.search(text) or any(name and re.search(r'(?<!\w)' + re.escape(name) + r'(?!\w)', text, re.I) for name in names):
                return None
        remaining = 1000
        for key, value in values.items():
            values[key] = value[:remaining] or None if value else None
            remaining -= len(values[key] or '')
        date = fact.day.isoformat()
        for field in ('createdDate', 'createdAt', 'created_at'):
            when = raw.get(field)
            if isinstance(when, str) and 'T' in when:
                try:
                    date = instant(datetime.fromisoformat(when)).isoformat()
                except ValueError:
                    continue
                break
        return {'provider': provider, 'rating': fact.quantity, 'date': date, **values}


def page(data, limit, token):
    start = 0
    if token:
        try:
            decoded = base64.b64decode(token + '=' * (-len(token) % 4), altchars=b'-_', validate=True).decode('ascii')
            if not re.fullmatch(r'[1-9][0-9]{0,8}', decoded) or cursor(int(decoded)) != token:
                raise ValueError()
            start = int(decoded)
        except (ValueError, UnicodeError):
            raise SiteError(400, 'invalid_cursor', 'Некорректный указатель страницы') from None
    end = start + limit
    return data[start:end], cursor(end) if end < len(data) else None


def cursor(index):
    return base64.urlsafe_b64encode(str(index).encode()).decode().rstrip('=')


def visibility_stamp(db, tenant):
    # SKU lifecycle edits also occur outside the settings router and in background jobs.
    return tuple(db.execute(select(func.count(SKU.id), func.max(SKU.updated_at))
        .join(SiteProduct, and_(SiteProduct.tenant_id == SKU.tenant_id, SiteProduct.sku_id == SKU.id))
        .where(SKU.tenant_id == tenant, SiteProduct.published.is_(True),
               SKU.status != 'archived', SKU.is_component.is_(False))).one())


def response(db, tenant, scopes, route, args):
    catalog = Catalog(db, tenant, scopes)
    next_cursor = None
    if route == 'meta':
        data = {'brand': catalog.profile['brand'], 'product_count': len(catalog.rows),
                'links': [{'provider': p, 'name': PROVIDERS[p], 'url': url} for p, value in catalog.profile['links'].items()
                          if p in PROVIDERS and (url := safe_url(value, BRAND_HOSTS[p]))]}
    elif route == 'categories':
        counts = Counter(cat['slug'] for product, _ in catalog.rows for cat in catalog.visible_categories(product))
        data = [{'slug': c['slug'], 'name': c['name'], 'count': counts[c['slug']]}
                for c in catalog.categories.values() if not c['hidden']]
    elif route == 'reviews':
        data = [r[3] for r in catalog.reviews(product=args.get('product'), provider=args.get('provider'))]
        data, next_cursor = page(data, min(args['limit'], calc_settings.get(db, tenant, 'site.reviews_limit')), args.get('cursor'))
    elif route == 'product':
        match = next(((p, saved) for p, saved in catalog.rows if args['slug'] in (p.code, catalog.slug(p, saved))), None)
        if not match:
            raise SiteError(404, 'product_not_found', 'Товар не найден или скрыт')
        data = catalog.product(*match)[0]
    else:
        matched = []
        for product, saved in catalog.rows:
            if args.get('category') and args['category'] not in {c['slug'] for c in catalog.visible_categories(product)}:
                continue
            if args.get('tag') and args['tag'] not in {t['slug'] for t in catalog.visible_tags(product)}:
                continue
            if args.get('provider') and args['provider'] not in catalog.offers[product.id]:
                continue
            if args.get('q') and args['q'].casefold() not in f'{catalog.title(product, saved)} {product.code}'.casefold():
                continue
            matched.append((product, saved))
        matched, next_cursor = page(matched, args['limit'], args.get('cursor'))
        data = [catalog.product(product, saved)[0] for product, saved in matched]
    updated = catalog.updated.isoformat() if catalog.updated else None
    if route == 'meta':
        data['updated_at'] = updated
    return {'data': data, 'meta': {'updated_at': updated, 'count': len(data) if isinstance(data, list) else 1,
                                   'next_cursor': next_cursor}}, catalog.deadline
