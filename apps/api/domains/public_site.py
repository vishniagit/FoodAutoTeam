"""API contract outside the authenticated application under /api."""
import hashlib
import json
import logging
from functools import lru_cache
from typing import Annotated, Generic, Literal, TypeVar
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import ClientDisconnect

from ..security import db_session
from ..services import shop, shop_feeds, shop_profiles, site_api as service, site_credentials as auth

router = APIRouter(prefix='/public/v1', tags=['Публичный API интернет-магазина'])
Provider = Literal['wb', 'ozon', 'ym']
ShopStatus = Literal['active', 'paused', 'archived', 'all']
StockDetail = Literal['warehouses']
ShopFields = Annotated[str | None, Query(max_length=1200,
    description='Группы или поля через запятую. Сужает профиль ключа. Доступные поля перечислены в meta.fields.')]
T = TypeVar('T')
VARY = 'Origin, X-Api-Key'
LOGGER = logging.getLogger(__name__)


class PublicSiteMeta(BaseModel):
    updated_at: str | None
    count: int
    next_cursor: str | None


class PublicSiteEnvelope(BaseModel, Generic[T]):
    data: T
    meta: PublicSiteMeta


class PublicSiteLabel(BaseModel):
    slug: str
    name: str


class PublicSiteCategory(PublicSiteLabel):
    count: int


class PublicSitePhoto(BaseModel):
    url: str
    width: int | None = None
    height: int | None = None


class PublicSiteNutrition(BaseModel):
    kcal: float | None
    protein_g: float | None
    fat_g: float | None
    carbs_g: float | None


class PublicSiteFact(BaseModel):
    name: str
    value: str


class PublicSiteLink(BaseModel):
    provider: Provider
    name: str
    url: str


class PublicSitePrice(BaseModel):
    provider: Provider
    price: float
    old_price: float | None
    discount_pct: float | None
    updated_at: str
    note: str


class PublicSiteAvailability(BaseModel):
    provider: Provider
    level: Literal['available', 'low', 'none']


class PublicSiteStock(BaseModel):
    provider: Provider
    quantity: int


class PublicSiteRating(BaseModel):
    provider: Provider
    value: float
    count: int
    note: str


class PublicSiteProduct(BaseModel):
    slug: str
    code: str
    title: str
    subtitle: str | None
    description: str | None
    categories: list[PublicSiteLabel]
    tags: list[PublicSiteLabel]
    photos: list[PublicSitePhoto]
    weight_g: float | None
    shelf_life: str | None
    composition: str | None
    nutrition: PublicSiteNutrition
    facts: list[PublicSiteFact]
    links: list[PublicSiteLink]
    prices: list[PublicSitePrice] | None = None
    availability: list[PublicSiteAvailability] | None = None
    rating: PublicSiteRating | None = None
    stock: list[PublicSiteStock] | None = None


class ShopSnapshot(BaseModel):
    as_of: str
    received_at: str
    stale: bool
    articles_unmatched: int


class ShopPublicSnapshot(BaseModel):
    as_of: str = None
    received_at: str = None
    stale: bool = None
    articles_unmatched: int = None


class ShopMeta(PublicSiteMeta):
    snapshot: ShopPublicSnapshot | None = None
    fields: list[str] = Field(default=None, description=(
        'Поля после пересечения разделов ключа, профиля и параметра fields. '
        'Для вложенных полей используется префикс fulfillment.'))


class ShopEnvelope(BaseModel, Generic[T]):
    data: T
    meta: ShopMeta


class ShopDeduction(BaseModel):
    reason: Literal['shipped_after_snapshot', 'quarantine', 'reserve', 'stale_snapshot', 'not_active']
    quantity: float
    label: str


class ShopWarehouse(BaseModel):
    name: str
    quantity: float


class ShopStock(BaseModel):
    code: str
    uid: str
    barcode: str | None
    quantity: int
    on_hand: int
    deductions: list[ShopDeduction]
    warehouses: list[ShopWarehouse] | None = None
    as_of: str
    received_at: str
    stale: bool
    assemblable: int | None = None


class ShopStockProjection(BaseModel):
    code: str = None
    uid: str = None
    barcode: str | None = None
    quantity: int = None
    on_hand: int = None
    deductions: list[ShopDeduction] = None
    warehouses: list[ShopWarehouse] | None = None
    as_of: str = None
    received_at: str = None
    stale: bool = None
    assemblable: int | None = None
    previous_codes: list[str] = None
    updated_at: str = None


class ShopComponent(BaseModel):
    code: str
    uid: str
    quantity: int


class ShopNomenclature(BaseModel):
    uid: str = None
    code: str = None
    previous_codes: list[str] = None
    barcode: str | None = None
    name: str = None
    brand: str = None
    category: str = None
    site_categories: list[PublicSiteLabel] = None
    tags: list[PublicSiteLabel] = None
    status: Literal['active', 'paused', 'archived'] = None
    status_label: str = None
    resume_on: str | None = None
    description: str | None = None
    photos: list[PublicSitePhoto] = None
    weight_g: float | None = None
    shelf_life: str | None = None
    composition: str | None = None
    nutrition: PublicSiteNutrition = None
    facts: list[PublicSiteFact] = None
    is_bundle: bool = None
    components: list[ShopComponent] = None
    links: list[PublicSiteLink] = None
    price: int | None = None
    marketplace_prices: list[PublicSitePrice] | None = None
    fulfillment: ShopStockProjection | None = None
    updated_at: str


class PublicSiteReviewedProduct(BaseModel):
    slug: str
    title: str


class PublicSiteReview(BaseModel):
    provider: Provider
    rating: int
    date: str
    text: str | None
    pros: str | None
    cons: str | None
    product: PublicSiteReviewedProduct


class PublicSiteBrand(BaseModel):
    brand: str
    product_count: int
    links: list[PublicSiteLink]
    updated_at: str | None


class PublicSiteErrorDetail(BaseModel):
    code: str
    message: str


class PublicSiteError(BaseModel):
    error: PublicSiteErrorDetail


ERRORS = {status: {'model': PublicSiteError, 'description': description} for status, description in {
    400: 'Некорректный запрос', 401: 'Нужен действующий ключ', 403: 'Нет доступа',
    405: 'Метод не разрешён', 422: 'Некорректные параметры', 429: 'Лимит запросов',
    500: 'Ошибка обработки запроса', 503: 'API интернет-магазина временно недоступен'}.items()}
HEAD_ERRORS = {status: {'description': error['description']} for status, error in ERRORS.items()}
DOC_AUTH = {'security': [{'ApiKeyHeader': []}, {'BrowserKeyQuery': []}]}
DOC_SHOP_AUTH = {'security': [{'ApiKeyHeader': []}]}
DOC_FEED_AUTH = {'security': [{'ApiKeyHeader': []}, {'FeedKeyQuery': []}]}


def errors_response(request, error):
    headers = {'Cache-Control': 'no-store', 'Vary': VARY}
    if error.status == 429:
        headers['Retry-After'] = '60'
    if error.status == 405:
        headers['Allow'] = 'GET, HEAD, OPTIONS'
    if request.method == 'HEAD':
        return Response(status_code=error.status, headers=headers)
    return JSONResponse({'error': {'code': error.code, 'message': error.message}}, status_code=error.status, headers=headers)


async def boundary(request, call_next):
    if not (request.url.path == '/public/v1' or request.url.path.startswith('/public/v1/')):
        return await call_next(request)
    # Uvicorn's access logger reads the original ASGI scope when the response starts.
    params = request.query_params
    request.state.site_query_keys = params.getlist('key')
    if request.state.site_query_keys:
        request.scope['query_string'] = urlencode([(k, v) for k, v in params.multi_items() if k != 'key']).encode()
    state = request.app.state.public_site
    peer = auth.peer(request)
    try:
        if not state.ip.allow(peer):
            raise service.SiteError(429, 'rate_limit', 'Слишком много запросов. Повторите через минуту')
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            raise service.SiteError(405, 'method_not_allowed', 'Доступны методы GET и HEAD')
        # Reject framed bodies without consuming a potentially unbounded stream.
        if request.headers.get('transfer-encoding') or request.headers.get('content-length', '0') != '0':
            raise service.SiteError(400, 'body_not_allowed', 'Запрос к API интернет-магазина не должен содержать тело')
        if request.method != 'OPTIONS' and await request.body():
            raise service.SiteError(400, 'body_not_allowed', 'Запрос к API интернет-магазина не должен содержать тело')
        response = await call_next(request)
        if response.status_code in (404, 405, 422) and not getattr(request.state, 'site_error', False):
            code, message = {404: ('not_found', 'Маршрут не найден'), 405: ('method_not_allowed', 'Доступны методы GET и HEAD'),
                             422: ('invalid_parameters', 'Некорректные параметры запроса')}[response.status_code]
            response = errors_response(request, service.SiteError(response.status_code, code, message))
    except service.SiteError as error:
        response = errors_response(request, error)
    except ClientDisconnect:
        response = Response(status_code=499)
    except SQLAlchemyError:
        LOGGER.warning('Хранилище API интернет-магазина недоступно')
        response = errors_response(request, service.SiteError(503, 'unavailable', 'API интернет-магазина временно недоступен'))
    except Exception:
        LOGGER.error('Ошибка обработки запроса API интернет-магазина')
        response = errors_response(request, service.SiteError(500, 'internal_error', 'Ошибка обработки запроса к API интернет-магазина'))
    if client_id := getattr(request.state, 'site_client', None):
        state.usage.record(client_id, response.status_code)
    if value := getattr(request.state, 'site_origin', None):
        response.headers['Access-Control-Allow-Origin'] = value
    if 'Vary' not in response.headers:
        response.headers['Vary'] = VARY
    return response


def handle_error(request, error):
    request.state.site_error = True
    return errors_response(request, error)


def credential(scope, *, feed=False):
    def access(request: Request, db=Depends(db_session)):
        query = request.state.site_query_keys
        headers = request.headers.getlist('x-api-key')
        if len(query) > 1 or len(headers) > 1:
            raise auth.unauthorized()
        client = auth.authenticate(db, header=headers[0] if headers else None, query=query[0] if query else None)
        request.state.site_client = client.id
        origin = request.headers.get('origin')
        browser_origin = client.kind == 'browser' and origin is not None
        if browser_origin and auth.origin_allowed(origin, client.origins):
            request.state.site_origin = origin
        if not request.app.state.public_site.clients.allow(client.id, limit=client.rate_per_minute):
            raise service.SiteError(429, 'rate_limit', 'Слишком много запросов. Повторите через минуту')
        if browser_origin and not getattr(request.state, 'site_origin', None):
            raise service.SiteError(403, 'origin_denied', 'Адрес витрины не разрешён для этого ключа')
        auth.authorize(client, scope=scope, feed=feed, address=auth.peer(request))
        return client
    return access


catalog_key = credential('catalog')
reviews_key = credential('reviews')
nomenclature_key = credential('nomenclature')
fulfillment_key = credential('fulfillment')
feed_catalog_key = credential('nomenclature', feed=True)
feed_stock_key = credential('fulfillment', feed=True)


def serve(request, db, client, route, args, model):
    scopes = tuple(sorted(set(client.scopes) & (service.BROWSER_SCOPES if client.kind == 'browser' else service.SCOPES.keys())))
    key = (client.tenant_id, route, tuple(sorted(args.items())), scopes, service.visibility_stamp(db, client.tenant_id))
    def build():
        payload, deadline = service.response(db, client.tenant_id, scopes, route, args)
        return encode(payload, model), deadline
    return render(request, client, key, build, 'application/json')


def encode(payload, model):
    # Validate the independent public contract even when FastAPI returns a prebuilt response.
    data = model.model_validate(payload).model_dump(mode='json', exclude_unset=True)
    return json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()


def render(request, client, key, build, media_type, *, filename=None):
    generation, cached = auth.CACHE.get(key)
    if cached is None:
        content, deadline = build()
        cached = content, 'W/"' + hashlib.sha256(content).hexdigest() + '"'
        auth.CACHE.put(key, generation, deadline, cached)
    content, etag = cached
    headers = {'ETag': etag, 'Vary': VARY,
               'Cache-Control': 'public, max-age=60' if client.kind == 'browser' else 'private, no-store'}
    if filename:
        headers['Content-Disposition'] = f'inline; filename={filename}'
    values = {tag.strip().removeprefix('W/') for tag in request.headers.get('if-none-match', '').split(',')}
    if '*' in values or etag.removeprefix('W/') in values:
        return Response(status_code=304, headers=headers)
    headers['Content-Length'] = str(len(content))
    return Response(content if request.method == 'GET' else b'', headers=headers, media_type=media_type)


def serve_shop(request, db, client, route, args, model=None, *, filename=None):
    scopes = tuple(sorted(set(client.scopes) & auth.FEED_SCOPES))
    stock_only = route == 'stock' or filename == 'stock.csv'
    if stock_only:
        scopes = ('fulfillment',)
    stamp = shop.cache_stamp(db, client.tenant_id, stock='fulfillment' in scopes,
                             catalog=not stock_only, prices='prices' in scopes)
    profile = shop_profiles.ShopProfile.model_validate(client.profile) if client.profile is not None else None
    key = (client.tenant_id, 'shop', route, filename, tuple(sorted(args.items())), scopes,
           client.id, client.version, profile.model_dump_json() if profile else None, stamp)

    def build():
        if filename:
            projection, rows = shop_feeds.generate(db, client.tenant_id, scopes, filename, args, profile=profile)
            return shop_feeds.render(filename, projection, rows, args), projection.expiry()
        payload, deadline = shop.response(db, client.tenant_id, scopes, route, args, profile=profile)
        return encode(payload, model), deadline

    media = f'{shop_feeds.MEDIA_TYPES[filename]}; charset=utf-8' if filename else 'application/json'
    return render(request, client, key, build, media, filename=filename)


@router.get('/products', response_model=PublicSiteEnvelope[list[PublicSiteProduct]], responses=ERRORS, openapi_extra=DOC_AUTH)
@router.head('/products', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_AUTH)
def products(request: Request, category: str | None = Query(None, max_length=160),
             tag: str | None = Query(None, max_length=160), provider: Provider | None = None,
             q: str | None = Query(None, max_length=120), limit: int = Query(50, ge=1, le=100),
             cursor: str | None = Query(None, max_length=24), client=Depends(catalog_key), db=Depends(db_session)):
    return serve(request, db, client, 'products', dict(category=category, tag=tag, provider=provider,
                 q=q, limit=limit, cursor=cursor), PublicSiteEnvelope[list[PublicSiteProduct]])


@router.get('/products/{slug}', response_model=PublicSiteEnvelope[PublicSiteProduct],
            responses={**ERRORS, 404: {'model': PublicSiteError, 'description': 'Товар скрыт или отсутствует'}}, openapi_extra=DOC_AUTH)
@router.head('/products/{slug}', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_AUTH)
def product(slug: str, request: Request, client=Depends(catalog_key), db=Depends(db_session)):
    return serve(request, db, client, 'product', {'slug': slug}, PublicSiteEnvelope[PublicSiteProduct])


@router.get('/categories', response_model=PublicSiteEnvelope[list[PublicSiteCategory]], responses=ERRORS, openapi_extra=DOC_AUTH)
@router.head('/categories', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_AUTH)
def categories(request: Request, client=Depends(catalog_key), db=Depends(db_session)):
    return serve(request, db, client, 'categories', {}, PublicSiteEnvelope[list[PublicSiteCategory]])


@router.get('/reviews', response_model=PublicSiteEnvelope[list[PublicSiteReview]], responses=ERRORS, openapi_extra=DOC_AUTH)
@router.head('/reviews', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_AUTH)
def reviews(request: Request, product: str | None = Query(None, max_length=160), provider: Provider | None = None,
            limit: int = Query(50, ge=1, le=50), cursor: str | None = Query(None, max_length=24),
            client=Depends(reviews_key), db=Depends(db_session)):
    return serve(request, db, client, 'reviews', dict(product=product, provider=provider, limit=limit, cursor=cursor),
                 PublicSiteEnvelope[list[PublicSiteReview]])


@router.get('/meta', response_model=PublicSiteEnvelope[PublicSiteBrand], responses=ERRORS, openapi_extra=DOC_AUTH)
@router.head('/meta', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_AUTH)
def meta(request: Request, client=Depends(catalog_key), db=Depends(db_session)):
    return serve(request, db, client, 'meta', {}, PublicSiteEnvelope[PublicSiteBrand])


@router.get('/nomenclature', response_model=ShopEnvelope[list[ShopNomenclature]], responses=ERRORS, openapi_extra=DOC_SHOP_AUTH)
@router.head('/nomenclature', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_SHOP_AUTH)
def nomenclature(request: Request, status: ShopStatus | None = None,
                 include_components: bool | None = None, fields: ShopFields = None, q: str | None = Query(None, max_length=120),
                 category: str | None = Query(None, max_length=160), updated_since: str | None = Query(None, max_length=40),
                 limit: int = Query(100, ge=1, le=500), cursor: str | None = Query(None, max_length=24),
                 client=Depends(nomenclature_key), db=Depends(db_session)):
    return serve_shop(request, db, client, 'nomenclature', dict(status=status, include_components=include_components,
        q=q, category=category, updated_since=updated_since, limit=limit, cursor=cursor, fields=fields), ShopEnvelope[list[ShopNomenclature]])


@router.get('/nomenclature/{code:path}', response_model=ShopEnvelope[ShopNomenclature],
            responses={**ERRORS, 404: {'model': PublicSiteError, 'description': 'Товар не найден или исключён'}}, openapi_extra=DOC_SHOP_AUTH)
@router.head('/nomenclature/{code:path}', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_SHOP_AUTH)
def nomenclature_item(code: str, request: Request, include_components: bool | None = None, fields: ShopFields = None,
                      client=Depends(nomenclature_key), db=Depends(db_session)):
    return serve_shop(request, db, client, 'item', dict(code=code, include_components=include_components, fields=fields), ShopEnvelope[ShopNomenclature])


@router.get('/stock/fulfillment', response_model=ShopEnvelope[list[ShopStockProjection]], responses=ERRORS, openapi_extra=DOC_SHOP_AUTH)
@router.head('/stock/fulfillment', response_class=Response, responses=HEAD_ERRORS, openapi_extra=DOC_SHOP_AUTH)
def fulfillment(request: Request, codes: str | None = Query(None, max_length=13000),
                updated_since: str | None = Query(None, max_length=40), detail: StockDetail | None = None,
                status: ShopStatus | None = None, include_components: bool | None = None, fields: ShopFields = None,
                limit: int = Query(200, ge=1, le=1000), cursor: str | None = Query(None, max_length=24),
                client=Depends(fulfillment_key), db=Depends(db_session)):
    return serve_shop(request, db, client, 'stock', dict(codes=codes, updated_since=updated_since,
        detail=detail, limit=limit, cursor=cursor, status=status, include_components=include_components, fields=fields),
        ShopEnvelope[list[ShopStockProjection]])


def feed_routes(filename):
    dependency = feed_stock_key if filename == 'stock.csv' else feed_catalog_key

    def feed(request: Request, status: ShopStatus | None = None, include_components: bool | None = None, fields: ShopFields = None,
             excel: bool = Query(False, description='Удержать штрихкоды текстом при открытии CSV в Excel'),
             client=Depends(dependency), db=Depends(db_session)):
        return serve_shop(request, db, client, 'feed', dict(status=status, include_components=include_components,
            excel=excel and filename.endswith('.csv'), fields=fields), filename=filename)

    path = '/feeds/' + filename
    name = filename.replace('.', '_')
    router.add_api_route(path, feed, name=name, methods=['GET'], response_class=Response, openapi_extra=DOC_FEED_AUTH,
        responses={**ERRORS, 200: {'content': {shop_feeds.MEDIA_TYPES[filename]: {'schema': {'type': 'string'}}}}})
    router.add_api_route(path, feed, name='head_' + name, methods=['HEAD'], response_class=Response,
        openapi_extra=DOC_FEED_AUTH, responses=HEAD_ERRORS)


for filename in shop.FEEDS:
    feed_routes(filename)


@router.options('/{path:path}', include_in_schema=False)
def preflight(path: str, request: Request, db=Depends(db_session)):
    origin = request.headers.get('origin')
    requested = request.headers.get('access-control-request-method', '')
    headers = {name.strip().lower() for name in request.headers.get('access-control-request-headers', '').split(',') if name.strip()}
    known = path in ('products', 'categories', 'reviews', 'meta') or (
        path.startswith('products/') and bool(path[9:]) and '/' not in path[9:])
    if not known:
        raise service.SiteError(404, 'not_found', 'Маршрут не найден')
    if requested != 'GET' or headers - {'x-api-key'} or not auth.preflight_allowed(db, origin):
        raise service.SiteError(403, 'origin_denied', 'Адрес витрины не разрешён для этого ключа')
    return Response(status_code=204, headers={'Access-Control-Allow-Origin': origin,
        'Access-Control-Allow-Methods': 'GET', 'Access-Control-Allow-Headers': 'X-Api-Key',
        'Access-Control-Max-Age': '600', 'Vary': 'Origin, Access-Control-Request-Method, Access-Control-Request-Headers'})


@lru_cache(maxsize=1)
def contract():
    schema = get_openapi(title='SlimTeam — API интернет-магазина', version='1.0.0', routes=router.routes)
    schema['components']['securitySchemes'] = {
        'ApiKeyHeader': {'type': 'apiKey', 'in': 'header', 'name': 'X-Api-Key'},
        'BrowserKeyQuery': {'type': 'apiKey', 'in': 'query', 'name': 'key', 'description': 'Только браузерный ключ витрины'},
        'FeedKeyQuery': {'type': 'apiKey', 'in': 'query', 'name': 'key', 'description': 'Ключ stf_, только для маршрутов /feeds/*'}}
    return schema


@router.get('/openapi.json', response_class=JSONResponse)
@router.head('/openapi.json', response_class=Response)
def openapi(request: Request):
    return JSONResponse(contract()) if request.method == 'GET' else Response(media_type='application/json')


@router.api_route('/{path:path}', methods=['GET', 'HEAD'], include_in_schema=False)
def missing(path: str):
    raise service.SiteError(404, 'not_found', 'Маршрут не найден')
