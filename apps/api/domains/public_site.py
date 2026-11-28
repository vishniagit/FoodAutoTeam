"""API contract outside the authenticated application under /api."""
import hashlib
import json
import logging
from functools import lru_cache
from typing import Generic, Literal, TypeVar
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from ..security import db_session
from ..services import site_api as service, site_credentials as auth

router = APIRouter(prefix='/public/v1', tags=['Публичный API сайта'])
Provider = Literal['wb', 'ozon', 'ym']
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
    500: 'Ошибка обработки запроса', 503: 'Сайт временно недоступен'}.items()}
HEAD_ERRORS = {status: {'description': error['description']} for status, error in ERRORS.items()}
DOC_AUTH = {'security': [{'ApiKeyHeader': []}, {'BrowserKeyQuery': []}]}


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
    peer = request.client.host if request.client else 'unknown'
    try:
        if not state.ip.allow(peer):
            raise service.SiteError(429, 'rate_limit', 'Слишком много запросов. Повторите через минуту')
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            raise service.SiteError(405, 'method_not_allowed', 'Доступны методы GET и HEAD')
        # Reject framed bodies without consuming a potentially unbounded stream.
        if request.headers.get('transfer-encoding') or request.headers.get('content-length', '0') != '0':
            raise service.SiteError(400, 'body_not_allowed', 'Запрос к сайту не должен содержать тело')
        if request.method != 'OPTIONS' and await request.body():
            raise service.SiteError(400, 'body_not_allowed', 'Запрос к сайту не должен содержать тело')
        response = await call_next(request)
        if response.status_code in (404, 405, 422) and not getattr(request.state, 'site_error', False):
            code, message = {404: ('not_found', 'Маршрут не найден'), 405: ('method_not_allowed', 'Доступны методы GET и HEAD'),
                             422: ('invalid_parameters', 'Некорректные параметры запроса')}[response.status_code]
            response = errors_response(request, service.SiteError(response.status_code, code, message))
    except service.SiteError as error:
        response = errors_response(request, error)
    except SQLAlchemyError:
        LOGGER.warning('Хранилище API сайта недоступно')
        response = errors_response(request, service.SiteError(503, 'unavailable', 'API сайта временно недоступен'))
    except Exception:
        LOGGER.error('Ошибка обработки запроса API сайта')
        response = errors_response(request, service.SiteError(500, 'internal_error', 'Ошибка обработки запроса сайта'))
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


def credential(scope):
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
            raise service.SiteError(403, 'origin_denied', 'Сайт не разрешён для этого ключа')
        if scope not in client.scopes:
            raise service.SiteError(403, 'scope_required', f'Ключу не выдан раздел «{service.SCOPES[scope]}»')
        return client
    return access


catalog_key = credential('catalog')
reviews_key = credential('reviews')


def serve(request, db, client, route, args, model):
    scopes = tuple(sorted(set(client.scopes) & (service.BROWSER_SCOPES if client.kind == 'browser' else service.SCOPES.keys())))
    key = (client.tenant_id, route, tuple(sorted(args.items())), scopes, service.visibility_stamp(db, client.tenant_id))
    generation, cached = auth.CACHE.get(key)
    if cached is None:
        payload, deadline = service.response(db, client.tenant_id, scopes, route, args)
        # Validate the independent public contract even when FastAPI returns a prebuilt response.
        data = model.model_validate(payload).model_dump(mode='json', exclude_unset=True)
        content = json.dumps(data, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
        cached = content, 'W/"' + hashlib.sha256(content).hexdigest() + '"'
        auth.CACHE.put(key, generation, deadline, cached)
    content, etag = cached
    headers = {'ETag': etag, 'Vary': VARY,
               'Cache-Control': 'public, max-age=60' if client.kind == 'browser' else 'private, no-store'}
    values = {tag.strip().removeprefix('W/') for tag in request.headers.get('if-none-match', '').split(',')}
    if '*' in values or etag.removeprefix('W/') in values:
        return Response(status_code=304, headers=headers)
    headers['Content-Length'] = str(len(content))
    return Response(content if request.method == 'GET' else b'', headers=headers, media_type='application/json')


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
        raise service.SiteError(403, 'origin_denied', 'Сайт не разрешён для этого ключа')
    return Response(status_code=204, headers={'Access-Control-Allow-Origin': origin,
        'Access-Control-Allow-Methods': 'GET', 'Access-Control-Allow-Headers': 'X-Api-Key',
        'Access-Control-Max-Age': '600', 'Vary': 'Origin, Access-Control-Request-Method, Access-Control-Request-Headers'})


@lru_cache(maxsize=1)
def contract():
    schema = get_openapi(title='SlimTeam — API сайта', version='1.0.0', routes=router.routes)
    schema['components']['securitySchemes'] = {
        'ApiKeyHeader': {'type': 'apiKey', 'in': 'header', 'name': 'X-Api-Key'},
        'BrowserKeyQuery': {'type': 'apiKey', 'in': 'query', 'name': 'key', 'description': 'Только ключ для сайта'}}
    return schema


@router.get('/openapi.json', response_class=JSONResponse)
@router.head('/openapi.json', response_class=Response)
def openapi(request: Request):
    return JSONResponse(contract()) if request.method == 'GET' else Response(media_type='application/json')


@router.api_route('/{path:path}', methods=['GET', 'HEAD'], include_in_schema=False)
def missing(path: str):
    raise service.SiteError(404, 'not_found', 'Маршрут не найден')
