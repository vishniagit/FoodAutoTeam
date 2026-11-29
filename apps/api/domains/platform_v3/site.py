"""Company website settings, using the platform session and audit."""
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr, StringConstraints
from sqlalchemy import and_, delete, func, select
from sqlalchemy.exc import IntegrityError

from ...marketplace_work_models import MarketplaceFact
from ...models import SKU, now
from ...security import db_session, permissions, require
from ...services import calc_settings, shop, shop_feeds, shop_handover, shop_profiles, site_api as site, site_credentials as auth
from ...services.audit import log
from ...services.cash_ledger import ledger_lock
from ...services.marketplace_work import instant
from ...site_models import (ApiClient, ApiClientUsage, ProductTag, ProductTagAssignment, SiteCategory, SiteHiddenReview,
                            SiteProduct, SiteProductCategory, SiteProfile)
from ..public_site import Provider, PublicSiteMeta, PublicSiteProduct, PublicSiteReview, ShopNomenclature, ShopStockProjection
from .ops_common import private_response

router = APIRouter(tags=['platform-site'], dependencies=[Depends(private_response)])
read_site = require('site.read')
write_site = require('site.write')
read_catalog = require('catalog.read')
write_catalog = require('catalog.write')
PathSlug = Annotated[str, StringConstraints(strip_whitespace=True, pattern=r'^[a-z0-9]+(?:-[a-z0-9]+)*$', max_length=160)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Identity = Annotated[str, StringConstraints(min_length=1, max_length=160)]
Color = Literal['neutral', 'accent', 'success', 'warning', 'danger', 'info']
Scope = Literal[*site.SCOPES]
Kind = Literal['browser', 'server', 'feed']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Version(Input):
    version: int = Field(ge=0)


class SiteSettingsClientInput(Input):
    name: Name
    kind: Kind
    scopes: list[Scope] = Field(min_length=1, max_length=len(site.SCOPES))
    origins: list[Annotated[str, StringConstraints(max_length=250)]] | None = Field(None, max_length=30)
    allowed_ips: list[Annotated[str, StringConstraints(max_length=64)]] = Field(default_factory=list, max_length=30)
    rate_per_minute: int | None = Field(None, ge=1, le=1200)
    expires_at: datetime | None = None
    purpose: shop_profiles.Purpose | None = None
    profile: shop_profiles.ShopProfile | None = Field(None, description='Профиль магазина. null сохраняет поведение выпуска 52.')


class SiteSettingsClientUpdate(SiteSettingsClientInput, Version):
    pass


class SiteSettingsClient(BaseModel):
    id: str
    name: str
    kind: Kind
    scopes: list[Scope]
    purpose: shop_profiles.Purpose
    profile: shop_profiles.ShopProfile | None
    profile_label: str | None
    origins: list[str]
    allowed_ips: list[str]
    rate_per_minute: int
    key_prefix: str
    created_at: datetime
    last_used_at: datetime | None
    expires_at: datetime | None
    revoked_at: datetime | None
    version: int
    requests: int = 0
    errors: int = 0
    rejected: int = 0


class SiteSettingsExportGroup(BaseModel):
    id: shop_profiles.GroupKey
    label: str
    fields: list[str]
    scopes: list[Scope]


class SiteSettingsExportPreset(BaseModel):
    id: str
    label: str
    groups: list[shop_profiles.GroupKey]


class SiteSettingsExportOptions(BaseModel):
    groups: list[SiteSettingsExportGroup]
    presets: list[SiteSettingsExportPreset]
    categories: list[str]
    statuses: dict[shop_profiles.Status, str]


class SiteSettingsExportPreview(Input):
    profile: shop_profiles.ShopProfile
    scopes: list[Scope] = Field(min_length=1, max_length=len(site.SCOPES))
    format: Literal['nomenclature', 'fulfillment', 'catalog.csv', 'stock.csv'] = 'nomenclature'


class SiteSettingsExportResult(BaseModel):
    rows: list[ShopNomenclature | ShopStockProjection] | None = None
    csv: str | None = None
    fields: list[str]
    count: int


class SiteSettingsNewClient(BaseModel):
    client: SiteSettingsClient
    key: str


class SiteSettingsVerify(Input):
    key: SecretStr
    origin: str | None = Field(None, max_length=250)
    format: Literal['site', 'nomenclature', 'fulfillment', 'catalog.yml', 'catalog.csv', 'stock.csv'] = 'site'


class SiteSettingsVerificationRow(BaseModel):
    code: str
    name: str | None = None
    price: int | None = None
    quantity: int | None = None


class SiteSettingsVerification(BaseModel):
    count: int
    scopes: list[Scope]
    error: str | None = None
    rows: list[SiteSettingsVerificationRow] | None = None


class SiteSettingsCategoryInput(Version):
    name: Name
    slug: PathSlug
    sort: int = Field(ge=-10000, le=10000)
    hidden: bool


class SiteSettingsCategory(SiteSettingsCategoryInput):
    id: str


class SiteSettingsTagInput(SiteSettingsCategoryInput):
    color: Color
    on_site: bool


class SiteSettingsTag(SiteSettingsTagInput):
    id: str


class SiteSettingsProductInput(Version):
    slug: PathSlug | None = None
    title: str | None = Field(None, max_length=300)
    subtitle: str | None = Field(None, max_length=300)
    description: str | None = Field(None, max_length=12000)
    photos: list[Annotated[str, StringConstraints(max_length=1500)]] = Field(default_factory=list, max_length=30)
    main_cards: dict[Provider, Identity] = Field(default_factory=dict)
    sort: int = Field(0, ge=-10000, le=10000)
    published: bool = False
    category_ids: list[Identity] = Field(default_factory=list, max_length=50)


class SiteSettingsProductRow(SiteSettingsProductInput):
    # Effective slugs can be legacy product codes.
    slug: str | None = None
    id: str
    code: str
    name: str
    status: str
    providers: list[Provider]
    photo_url: str | None
    tags: list[SiteSettingsTag]


class SiteSettingsCardOption(BaseModel):
    id: str
    external: str
    name: str


class SiteSettingsProductDetail(BaseModel):
    row: SiteSettingsProductRow
    preview: PublicSiteProduct
    preview_meta: PublicSiteMeta
    description_source: str
    photo_options: list[str]
    card_options: dict[Provider, list[SiteSettingsCardOption]]
    default_cards: dict[Provider, str]


class SiteSettingsProductList(BaseModel):
    items: list[SiteSettingsProductRow]
    active_publishable_count: int


class SiteSettingsBatchItem(Version):
    id: Identity


class SiteSettingsProductBatch(Input):
    items: list[SiteSettingsBatchItem] = Field(min_length=1, max_length=500)
    action: Literal['publish', 'hide', 'category']
    category_id: Identity | None = None


class SiteSettingsSuccess(BaseModel):
    count: int


class SiteSettingsProfile(Version):
    brand: str = Field(max_length=120)
    links: dict[Provider, Annotated[str, StringConstraints(max_length=1500)]]
    facts: list[Name] = Field(max_length=50)


class SiteSettingsCharacteristic(BaseModel):
    name: str
    count: int
    allowed: bool


class SiteSettingsOptions(BaseModel):
    profile: SiteSettingsProfile
    categories: list[SiteSettingsCategory]
    scopes: dict[str, str]
    origins: list[str]
    rates: dict[Kind, int]
    characteristics: list[SiteSettingsCharacteristic]


class SiteSettingsSiteReview(BaseModel):
    id: str
    hidden: bool
    version: int
    review: PublicSiteReview


class SiteSettingsReviewEdit(Version):
    hidden: bool


class SiteSettingsTagsEdit(Input):
    items: list[SiteSettingsBatchItem] = Field(min_length=1, max_length=500)
    tag_ids: list[Identity] = Field(max_length=100)
    action: Literal['replace', 'add', 'remove'] = 'replace'


class SiteSettingsTagAssignment(BaseModel):
    id: str
    version: int
    tags: list[SiteSettingsTag]


def item(db, model, tenant, identity, message):
    row = db.scalar(select(model).where(model.tenant_id == tenant, model.id == identity))
    if row is None:
        raise HTTPException(404, message)
    return row


def lock(db, user):
    tenant = user['tenant_id']
    ledger_lock(db, 'site:' + tenant)
    return tenant


def version(row, expected):
    if expected != (row.version if row else 0):
        raise HTTPException(409, 'Данные уже изменились. Обновите страницу и повторите действие.')


def commit(db, tenant):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Такой адрес уже используется. Обновите страницу и выберите другой адрес.') from None
    auth.CACHE.invalidate(tenant)


def client_data(row):
    profile = shop_profiles.ShopProfile.model_validate(row.profile) if row.profile is not None else None
    return SiteSettingsClient.model_validate({
        **{key: getattr(row, key) for key in SiteSettingsClient.model_fields if hasattr(row, key)},
        'purpose': row.purpose or shop_profiles.PURPOSES[row.kind],
        'profile_label': shop_profiles.label(profile, row.scopes) if set(row.scopes) & auth.FEED_SCOPES else None,
    })


def export_profile(profile, scopes):
    try:
        shop_profiles.validate(profile, scopes)
    except site.SiteError as error:
        raise HTTPException(error.status, error.message) from None


@router.get('/settings/site/clients/profile-options', response_model=SiteSettingsExportOptions)
def profile_options(user=Depends(read_site), db=Depends(db_session)):
    categories = db.scalars(select(SKU.category).where(SKU.tenant_id == user['tenant_id'],
        SKU.category != '', SKU.status.in_(shop_profiles.STATUSES)).distinct().order_by(SKU.category))
    return {'groups': [dict(id=key, label=group.label, scopes=group.scopes, fields=[field.key for field in group.fields])
                       for key, group in shop_profiles.GROUPS.items()],
            'presets': [dict(id=key, label=label, groups=groups) for key, (label, groups) in shop_profiles.PRESETS.items()],
            'categories': list(categories), 'statuses': shop_profiles.STATUSES}


@router.post('/settings/site/clients/profile-preview', response_model=SiteSettingsExportResult,
             response_model_exclude_unset=True)
def profile_preview(body: SiteSettingsExportPreview, user=Depends(read_site), db=Depends(db_session)):
    scopes = set(body.scopes) & auth.FEED_SCOPES
    export_profile(body.profile, scopes)
    stock = body.format in ('fulfillment', 'stock.csv')
    scope = 'fulfillment' if stock else 'nomenclature'
    if scope not in scopes:
        raise HTTPException(422, f'Для предпросмотра нужен раздел «{site.SCOPES[scope]}»')
    tenant = user['tenant_id']
    if body.format in ('catalog.csv', 'stock.csv'):
        projection, rows = shop_feeds.generate(db, tenant, scopes, body.format, {}, profile=body.profile)
        root, warehouse = shop_profiles.fieldsets(projection.scopes, body.profile, stock_only=stock,
                                                  warehouses=projection.detail)
        content = shop_feeds.render(body.format, projection, rows[:5], {}).decode('utf-8-sig')
        return {'csv': content, 'fields': list(root | warehouse), 'count': min(5, len(rows))}
    payload, _ = shop.response(db, tenant, {scope} if stock else scopes, 'stock' if stock else 'nomenclature',
                               {'limit': 5}, profile=body.profile)
    return {'rows': payload['data'], 'fields': payload['meta']['fields'], 'count': payload['meta']['count']}


@router.get('/settings/site/clients/{identity}/handover', response_class=Response,
            responses={200: {'content': {media: {'schema': {'type': 'string'}}
                        for media in ('text/html', 'text/markdown')}}})
def handover(identity: str, request: Request, format: Literal['html', 'md'] = 'html',
             user=Depends(read_site), db=Depends(db_session)):
    tenant = user['tenant_id']
    row = item(db, ApiClient, tenant, identity, 'Ключ не найден')
    scopes = set(row.scopes) & auth.FEED_SCOPES
    if row.kind == 'browser' or not scopes & {'nomenclature', 'fulfillment'}:
        raise HTTPException(422, 'Инструкция доступна для ключей с данными интернет-магазина')
    profile = shop_profiles.ShopProfile.model_validate(row.profile) if row.profile is not None else None
    brand = db.get(SiteProfile, tenant)
    base = request.base_url.replace(path='', query='', fragment='')
    origin = auth.option_origin(str(base)) or (
        str(base) if base.scheme == 'http' and auth.option_origin(str(base.replace(scheme='https'))) else '')
    if not origin:
        raise HTTPException(422, 'Откройте платформу по её публичному адресу')
    content = shop_handover.render(name=row.name, kind=row.kind, company=brand.brand if brand and brand.brand else 'SlimTeam',
        base=f'{origin}/public/v1', scopes=scopes, profile=profile, rate=row.rate_per_minute,
        allowed_ips=row.allowed_ips, expires_at=row.expires_at, stop_hours=shop.stock_stop_hours(db, tenant, profile),
        include_paused=calc_settings.get(db, tenant, 'shop.include_paused'), format=format)
    return Response(content, media_type='text/html' if format == 'html' else 'text/markdown', headers={
        'Cache-Control': 'private, no-store', 'Content-Disposition': f'attachment; filename="slimteam-shop.{format}"',
        'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; sandbox",
        'X-Content-Type-Options': 'nosniff',
    })


@router.get('/settings/site/clients', response_model=list[SiteSettingsClient])
def clients(user=Depends(read_site), db=Depends(db_session)):
    rows = list(db.scalars(select(ApiClient).where(ApiClient.tenant_id == user['tenant_id'])
                           .order_by(ApiClient.created_at.desc(), ApiClient.id)))
    usage = ApiClientUsage
    stats = {entry[0]: entry[1:] for entry in db.execute(select(
        usage.client_id, func.sum(usage.requests), func.sum(usage.errors), func.sum(usage.rejected))
        .where(usage.client_id.in_([r.id for r in rows]), usage.day >= now().date() - timedelta(days=6))
        .group_by(usage.client_id))}
    return [client_data(r).model_copy(update=dict(zip(('requests', 'errors', 'rejected'), stats.get(r.id, (0, 0, 0)), strict=True)))
            for r in rows]


def client_values(body, source=None):
    try:
        values = auth.config(body.kind, body.scopes, body.origins, body.rate_per_minute, body.allowed_ips,
                             saved_origins=source.origins if source else ())
    except site.SiteError as error:
        raise HTTPException(error.status, error.message) from None
    purpose = body.purpose or (source.purpose if source else None) or shop_profiles.PURPOSES[body.kind]
    if (body.kind == 'browser') != (purpose == 'site') or body.kind == 'feed' and purpose != 'shop':
        raise HTTPException(422, 'Назначение не подходит для этого типа ключа')
    profile = body.profile
    if 'profile' not in body.model_fields_set:
        if source and source.profile is not None:
            profile = shop_profiles.ShopProfile.model_validate(source.profile)
        elif source is None and purpose == 'shop':
            groups = shop_profiles.preset('sku_stock', values['scopes'])
            if 'ids' not in groups:
                raise HTTPException(422, 'Выдайте ключу раздел номенклатуры или остатков фулфилмента')
            profile = shop_profiles.ShopProfile(groups=groups)
    export_profile(profile, values['scopes'])
    return {**values, 'name': body.name, 'expires_at': instant(body.expires_at), 'purpose': purpose,
            'profile': profile.model_dump(mode='json') if profile is not None else None}


@router.post('/settings/site/clients', response_model=SiteSettingsNewClient, status_code=201)
def create_client(body: SiteSettingsClientInput, user=Depends(write_site), db=Depends(db_session)):
    values = client_values(body)
    tenant = lock(db, user)
    key = auth.new_key(body.kind)
    row = ApiClient(tenant_id=tenant, created_by=user['id'], kind=body.kind,
                    key_prefix=key[:12], key_hash=auth.hash_key(key), **values)
    db.add(row)
    db.flush()
    log(db, user, 'site.client_created', {'key_prefix': row.key_prefix, 'kind': row.kind, 'scopes': row.scopes,
                                         'allowed_ips': row.allowed_ips, 'purpose': row.purpose, 'profile': row.profile})
    commit(db, tenant)
    return {'client': client_data(row), 'key': key}


@router.put('/settings/site/clients/{identity}', response_model=SiteSettingsClient)
def edit_client(identity: str, body: SiteSettingsClientUpdate, user=Depends(write_site), db=Depends(db_session)):
    tenant = lock(db, user)
    row = item(db, ApiClient, tenant, identity, 'Ключ не найден')
    version(row, body.version)
    if row.revoked_at or body.kind != row.kind:
        raise HTTPException(422, 'Тип ключа неизменяем. Отозванный ключ можно только заменить новым.')
    before = row.profile
    for field, value in client_values(body, row).items():
        setattr(row, field, value)
    row.version += 1
    log(db, user, 'site.client_changed', {'key_prefix': row.key_prefix, 'version': row.version, 'scopes': row.scopes,
                                         'allowed_ips': row.allowed_ips, 'purpose': row.purpose,
                                         'profile_before': before, 'profile': row.profile})
    commit(db, tenant)
    return client_data(row)


@router.post('/settings/site/clients/{identity}/revoke', response_model=SiteSettingsClient)
def revoke_client(identity: str, body: Version, user=Depends(write_site), db=Depends(db_session)):
    tenant = lock(db, user)
    row = item(db, ApiClient, tenant, identity, 'Ключ не найден')
    version(row, body.version)
    if not row.revoked_at:
        row.revoked_at, row.revoked_by = now(), user['id']
        row.version += 1
        log(db, user, 'site.client_revoked', {'key_prefix': row.key_prefix, 'version': row.version})
        commit(db, tenant)
    return client_data(row)


@router.post('/settings/site/clients/check', response_model=SiteSettingsVerification, response_model_exclude_unset=True)
def verify(body: SiteSettingsVerify, request: Request, user=Depends(read_site), db=Depends(db_session)):
    row = None
    try:
        row = auth.authenticate(db, header=body.key.get_secret_value(), tenant=user['tenant_id'])
        if row.kind == 'browser' and body.origin and not auth.origin_allowed(body.origin, row.origins):
            raise site.SiteError(403, 'origin_denied', 'Адрес витрины не разрешён для этого ключа')
        feed = body.format in shop.FEEDS
        scope = shop_feeds.feed_scope(body.format) if feed else {
            'nomenclature': 'nomenclature', 'fulfillment': 'fulfillment', 'site': 'catalog',
        }[body.format]
        auth.authorize(row, scope=scope, feed=feed, address=auth.peer(request))
        if body.format != 'site':
            scopes = set(row.scopes) & auth.FEED_SCOPES
            profile = shop_profiles.ShopProfile.model_validate(row.profile) if row.profile is not None else None
            stock = scope == 'fulfillment'
            if feed:
                projection, rows = shop_feeds.generate(db, user['tenant_id'], scopes, body.format, {}, profile=profile)
            else:
                projection = shop.Shop(db, user['tenant_id'], scopes, catalog=not stock, profile=profile)
                rows = projection.stocks({}) if stock else projection.products({})
            projected, _ = projection.export(rows[:20], {}, stock=stock)
            preview = []
            for r in projected:
                values = r | (r.get('fulfillment') or {})
                sample = {key: values[key] for key in ('code', 'name', 'price', 'quantity') if key in values}
                if profile is None:
                    sample.setdefault('quantity', None)
                preview.append(sample)
            return {'count': len(rows), 'scopes': row.scopes, 'rows': preview}
        payload, _ = site.response(db, user['tenant_id'], row.scopes, 'meta', {})
        return {'count': payload['data']['product_count'], 'scopes': row.scopes, 'error': None}
    except site.SiteError as error:
        return {'count': 0, 'scopes': row.scopes if row else [], 'error': error.message}


def tag_data(tag):
    return SiteSettingsTag.model_validate(tag, from_attributes=True)


def site_row(catalog, sku, saved):
    data = {key: getattr(saved, key) for key in ('slug', 'title', 'subtitle', 'description', 'photos', 'main_cards',
                                                'sort', 'published', 'version')} if saved else {'version': 0}
    cards = catalog.selected_cards(sku, saved)
    first = next((photos[0]['url'] for provider, offer in cards.items()
                  if (photos := site.card_photos(provider, *catalog.cards.get(site.card_key(offer), ({}, {}, None))[:2]))), None)
    if saved and saved.photos:
        choices = {p['url'] for p in catalog.photos_for(sku)}
        first = next((url for url in saved.photos if url in choices), first)
    return {'id': sku.id, 'code': sku.code, 'name': sku.name, 'status': sku.status, 'photo_url': first,
            'providers': list(cards), 'category_ids': catalog.product_categories[sku.id],
            'tags': [tag_data(tag) for tag in catalog.tag_rows[sku.id]], **data}


@router.get('/settings/site/products', response_model=SiteSettingsProductList)
def product_list(user=Depends(read_site), db=Depends(db_session)):
    catalog = site.Catalog(db, user['tenant_id'], ['catalog'], private=True)
    items = [site_row(catalog, sku, row) for sku, row in catalog.rows]
    return {'items': items, 'active_publishable_count': sum(r['status'] == 'active' and bool(r['providers']) for r in items)}


@router.get('/settings/site/products/{identity}', response_model=SiteSettingsProductDetail, response_model_exclude_unset=True)
def product_detail(identity: str, user=Depends(read_site), db=Depends(db_session)):
    # The browser preview uses all browser scopes, including display toggles.
    catalog = site.Catalog(db, user['tenant_id'], site.BROWSER_SCOPES, private=True, sku_ids=[identity])
    if not catalog.rows:
        raise HTTPException(404, 'Товар не найден')
    sku, row = catalog.rows[0]
    preview, source = catalog.product(sku, row)
    return {'row': SiteSettingsProductRow.model_validate(site_row(catalog, sku, row)).model_dump(), 'preview': preview,
            'preview_meta': {'updated_at': catalog.updated.isoformat() if catalog.updated else None, 'count': 1, 'next_cursor': None},
            'description_source': source, 'photo_options': [p['url'] for p in catalog.photos_for(sku)],
            'default_cards': {p: o.id for p, o in catalog.selected_cards(sku, None).items()},
            'card_options': {p: [{'id': o.id, 'external': o.external_sku, 'name': o.name} for o in rows]
                             for p, rows in catalog.offers[sku.id].items()}}


def update_categories(db, tenant, sku_id, ids):
    relation = SiteProductCategory
    current = list(db.scalars(select(relation).where(relation.tenant_id == tenant, relation.sku_id == sku_id)))
    for row in current:
        if row.category_id not in ids:
            db.delete(row)
    for identity in dict.fromkeys(ids):
        if identity not in {row.category_id for row in current}:
            db.add(relation(tenant_id=tenant, sku_id=sku_id, category_id=identity))


def save_product(db, user, sku, row, values):
    if row is None:
        row = SiteProduct(tenant_id=user['tenant_id'], sku_id=sku.id, version=0)
        db.add(row)
    for field, value in values.items():
        setattr(row, field, value)
    row.version += 1
    row.updated_at, row.updated_by = now(), user['id']
    log(db, user, 'site.product_changed', {'sku_id': sku.id, 'version': row.version, 'published': row.published, 'slug': row.slug})


def validate_slug(sku, value, catalog):
    effective = value or sku.code
    if not effective or len(effective) > 160 or any(c in effective for c in '/\\?#'):
        raise HTTPException(422, 'Задайте адрес товара для витрины магазина')
    if any(other.id != sku.id and (effective == other.code or effective == catalog.slug(other, row))
           for other, row in catalog.rows):
        raise HTTPException(409, 'Такой адрес уже используется другим товаром')


@router.put('/settings/site/products/{identity}', response_model=SiteSettingsProductDetail, response_model_exclude_unset=True)
def edit_product(identity: str, body: SiteSettingsProductInput, user=Depends(write_site), db=Depends(db_session)):
    tenant = lock(db, user)
    catalog = site.Catalog(db, tenant, ['catalog'], private=True)
    match = next(((sku, row) for sku, row in catalog.rows if sku.id == identity), None)
    if not match:
        raise HTTPException(404, 'Товар не найден')
    sku, row = match
    version(row, body.version)
    values = body.model_dump(exclude={'version', 'category_ids'})
    for field in ('title', 'subtitle', 'description'):
        value = values[field]
        values[field] = site.plain(value)
        if value and value.strip() and values[field] is None:
            raise HTTPException(422, 'Название, подзаголовок и описание должны быть обычным текстом без HTML')
    if body.published and sku.status == 'archived' and not (row and row.published):
        raise HTTPException(422, 'Архивный товар нельзя опубликовать')
    validate_slug(sku, body.slug, catalog)
    if set(body.category_ids) - catalog.categories.keys():
        raise HTTPException(422, 'Категория не найдена')
    if set(body.photos) - {p['url'] for p in catalog.photos_for(sku)}:
        raise HTTPException(422, 'Фото должно быть из карточки товара или из опубликованных изображений')
    if any(not any(o.id == identity for o in catalog.offers[sku.id].get(provider, []))
           for provider, identity in body.main_cards.items()):
        raise HTTPException(422, 'Главная карточка должна быть связана с этим товаром')
    values['photos'] = list(dict.fromkeys(values['photos']))
    save_product(db, user, sku, row, values)
    update_categories(db, tenant, sku.id, body.category_ids)
    from ...services import site_tracking
    site_tracking.refresh(db, user, [sku.id])
    commit(db, tenant)
    return product_detail(identity, user, db)


@router.post('/settings/site/products/batch', response_model=SiteSettingsSuccess)
def product_batch(body: SiteSettingsProductBatch, user=Depends(write_site), db=Depends(db_session)):
    tenant = lock(db, user)
    catalog = site.Catalog(db, tenant, ['catalog'], private=True)
    products = {sku.id: (sku, row) for sku, row in catalog.rows}
    if body.action == 'category' and body.category_id not in catalog.categories:
        raise HTTPException(422, 'Категория не найдена')
    expected = {entry.id: entry.version for entry in body.items}
    if expected.keys() - products.keys():
        raise HTTPException(404, 'Товар не найден')
    for identity, expected_version in expected.items():
        sku, row = products[identity]
        version(row, expected_version)
        values = {'published': row.published if row else False}
        if body.action == 'category':
            update_categories(db, tenant, sku.id, [*catalog.product_categories[sku.id], body.category_id])
        else:
            if body.action == 'publish':
                if sku.status == 'archived':
                    raise HTTPException(422, 'Архивный товар нельзя опубликовать')
                validate_slug(sku, row.slug if row else None, catalog)
            values['published'] = body.action == 'publish'
        save_product(db, user, sku, row, values)
    from ...services import site_tracking
    site_tracking.refresh(db, user, expected.keys())
    commit(db, tenant)
    return {'count': len(expected)}


@router.get('/settings/site', response_model=SiteSettingsOptions)
def options(user=Depends(read_site), db=Depends(db_session)):
    tenant = user['tenant_id']
    catalog = site.Catalog(db, tenant, ['catalog'], private=True)
    found = {}
    for sku, _ in catalog.rows:
        names = {name for offer in catalog.offers[sku.id].get('wb', [])
                 for name in site.attributes(catalog.cards.get(site.card_key(offer), ({}, {}, None))[0], {})[0]}
        for name in names:
            found[name] = found.get(name, 0) + 1
    return {'profile': catalog.profile, 'categories': [{'id': k, **v} for k, v in catalog.categories.items()],
            'scopes': site.SCOPES, 'origins': auth.DEFAULT_ORIGINS, 'rates': auth.DEFAULT_RATES,
            'characteristics': [{'name': name, 'count': count, 'allowed': not bool(site.PRIVATE_FACT.search(name))}
                                for name, count in sorted(found.items())]}


@router.put('/settings/site/profile', response_model=SiteSettingsProfile)
def edit_profile(body: SiteSettingsProfile, user=Depends(write_site), db=Depends(db_session)):
    tenant = lock(db, user)
    row = db.get(SiteProfile, tenant)
    version(row, body.version)
    available = {entry['name'] for entry in options(user, db)['characteristics'] if entry['allowed']} | set(site.INITIAL_FACTS)
    if row:
        available.update(name for name in row.facts if not site.PRIVATE_FACT.search(name))
    if set(body.facts) - available:
        raise HTTPException(422, 'Выберите разрешённые характеристики из списка')
    links = {provider: value.strip() for provider, value in body.links.items() if value.strip()}
    if any(not site.safe_url(value, site.BRAND_HOSTS[provider]) for provider, value in links.items()):
        raise HTTPException(422, 'Введите HTTPS-ссылку на страницу бренда на соответствующей площадке без параметров')
    if row is None:
        row = SiteProfile(tenant_id=tenant, version=0)
        db.add(row)
    row.version += 1
    row.brand, row.links, row.facts, row.updated_at = site.plain(body.brand, 120) or '', links, list(dict.fromkeys(body.facts)), now()
    log(db, user, 'site.profile_changed', {'version': row.version, 'links': list(links), 'facts': row.facts})
    commit(db, tenant)
    return site.profile(db, tenant)


def edit_label(db, user, model, identity, body):
    tenant = lock(db, user)
    row = db.scalar(select(model).where(model.tenant_id == tenant, model.id == identity)) if identity else None
    initial = model is SiteCategory and identity in site.INITIAL_CATEGORIES
    if identity and row is None and not initial:
        raise HTTPException(404, 'Запись справочника не найдена')
    version(row, body.version)
    if model is SiteCategory and any(key != identity and value['slug'] == body.slug
                                    for key, value in site.categories(db, tenant).items()):
        raise HTTPException(409, 'Такой адрес категории уже используется')
    if row is None:
        row = model(tenant_id=tenant, version=0, **({'id': identity} if initial else {}))
        db.add(row)
    for field, value in body.model_dump(exclude={'version'}).items():
        setattr(row, field, value)
    row.version += 1
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, 'Такой адрес уже используется') from None
    log(db, user, f'site.{model.__tablename__}_changed', {'id': row.id, 'version': row.version, 'slug': row.slug})
    commit(db, tenant)
    return row


@router.post('/settings/site/categories', response_model=SiteSettingsCategory, status_code=201)
def create_category(body: SiteSettingsCategoryInput, user=Depends(write_site), db=Depends(db_session)):
    return SiteSettingsCategory.model_validate(edit_label(db, user, SiteCategory, None, body), from_attributes=True)


@router.put('/settings/site/categories/{identity}', response_model=SiteSettingsCategory)
def edit_category(identity: str, body: SiteSettingsCategoryInput, user=Depends(write_site), db=Depends(db_session)):
    return SiteSettingsCategory.model_validate(edit_label(db, user, SiteCategory, identity, body), from_attributes=True)


@router.get('/settings/site/reviews', response_model=list[SiteSettingsSiteReview])
def reviews(offset: int = Query(0, ge=0), user=Depends(read_site), db=Depends(db_session)):
    catalog = site.Catalog(db, user['tenant_id'], ['reviews'])
    return [{'id': i, 'hidden': hidden, 'version': v, 'review': review}
            for i, hidden, v, review in catalog.reviews(include_hidden=True)[offset:offset + 100]]


@router.put('/settings/site/reviews/{identity}', response_model=Version)
def edit_review(identity: str, body: SiteSettingsReviewEdit, user=Depends(write_site), db=Depends(db_session)):
    tenant = lock(db, user)
    fact = item(db, MarketplaceFact, tenant, identity, 'Отзыв не найден')
    if fact.kind != 'reviews':
        raise HTTPException(404, 'Отзыв не найден')
    row = db.get(SiteHiddenReview, (tenant, identity))
    version(row, body.version)
    if row is None:
        row = SiteHiddenReview(tenant_id=tenant, review_id=identity, version=0)
        db.add(row)
    row.hidden = body.hidden
    row.version += 1
    log(db, user, 'site.review_visibility_changed', {'review_id': identity, 'hidden': row.hidden, 'version': row.version})
    commit(db, tenant)
    return {'version': row.version}


@router.get('/settings/product-tags', response_model=list[SiteSettingsTag])
def tags(user=Depends(read_catalog), db=Depends(db_session)):
    return [tag_data(row) for row in db.scalars(select(ProductTag).where(ProductTag.tenant_id == user['tenant_id'])
                                                .order_by(ProductTag.sort, ProductTag.slug))]


@router.post('/settings/product-tags', response_model=SiteSettingsTag, status_code=201)
def create_tag(body: SiteSettingsTagInput, user=Depends(write_catalog), db=Depends(db_session)):
    return tag_data(edit_label(db, user, ProductTag, None, body))


@router.put('/settings/product-tags/{identity}', response_model=SiteSettingsTag)
def edit_tag(identity: str, body: SiteSettingsTagInput, user=Depends(write_catalog), db=Depends(db_session)):
    return tag_data(edit_label(db, user, ProductTag, identity, body))


def assigned(db, tenant, ids):
    relation = ProductTagAssignment
    result = {identity: [] for identity in ids}
    for sku, row in db.execute(select(relation.sku_id, ProductTag).join(ProductTag,
            and_(ProductTag.id == relation.tag_id, ProductTag.tenant_id == relation.tenant_id))
            .where(relation.tenant_id == tenant, relation.sku_id.in_(ids)).order_by(ProductTag.sort, ProductTag.slug)):
        result[sku].append(tag_data(row))
    return result


@router.get('/product-tags/assignments', response_model=list[SiteSettingsTagAssignment])
def assignments(ids: list[Identity] = Query(max_length=500), user=Depends(read_catalog), db=Depends(db_session)):
    tenant = user['tenant_id']
    products = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(ids))))
    values = assigned(db, tenant, [sku.id for sku in products])
    return [{'id': sku.id, 'version': sku.version, 'tags': values[sku.id]} for sku in products]


@router.put('/product-tags/assignments', response_model=SiteSettingsSuccess)
def assign(body: SiteSettingsTagsEdit, user=Depends(write_catalog), db=Depends(db_session)):
    tenant = lock(db, user)
    requested = {item.id: item.version for item in body.items}
    products = list(db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(requested))
                               .order_by(SKU.id).with_for_update()))
    if len(products) != len(requested):
        raise HTTPException(404, 'Товар не найден')
    tag_rows = {tag.id: tag for tag in tags(user, db)}
    wanted = set(body.tag_ids)
    if wanted - tag_rows.keys():
        raise HTTPException(422, 'Метка не найдена')
    current = assigned(db, tenant, requested)
    relation = ProductTagAssignment
    for sku in products:
        version(sku, requested[sku.id])
        before = {tag.id for tag in current[sku.id]}
        after = before | wanted if body.action == 'add' else before - wanted if body.action == 'remove' else wanted
        if any(tag_rows[tag].hidden for tag in after - before):
            raise HTTPException(422, 'Скрытую метку нельзя назначить')
        if before == after:
            continue
        db.execute(delete(relation).where(relation.tenant_id == tenant, relation.sku_id == sku.id, relation.tag_id.in_(before - after)))
        db.add_all(relation(tenant_id=tenant, sku_id=sku.id, tag_id=tag) for tag in sorted(after - before))
        sku.version += 1
        log(db, user, 'site.product_tags_changed', {'sku_id': sku.id, 'before': sorted(before), 'after': sorted(after),
                                                   'version': sku.version})
    commit(db, tenant)
    return {'count': len(products)}
