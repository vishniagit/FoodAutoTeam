"""V3 marketing screens and write actions."""
from datetime import date, timedelta
from io import BytesIO
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from openpyxl import Workbook
from reportlab.graphics import renderSVG
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing

from ...marketing_models import MarketingCreator as Creator, MarketingPlacement as Placement, ShortLink
from ...models import SKU
from ...security import db_session, require
from ...services import marketing as service, marketing_expenses as expenses, marketing_links as links
from ...services.audit import log
from ...services.operations import claim, owned
from sqlalchemy.exc import IntegrityError
from . import marketing_schemas as s
from .ops_common import private_response, whole_assortment

router = APIRouter(prefix='/marketing', dependencies=[Depends(private_response), Depends(whole_assortment)])
reader = require('marketing.read')
writer = require('marketing.write')
finance = require('finance.read')
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def base(request):
    return links.link_base(str(request.base_url))


def write(db, user, operation):
    try:
        links.transaction_lock(db, user['tenant_id'])
        result = operation()
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Данные уже существуют или изменились. Обновите страницу') from None


def period(since, until, limit=400):
    if until < since or (until - since).days >= limit:
        raise HTTPException(422, f'Выберите период до {limit} дней')


@router.get('/creators', response_model=list[s.MarketingCreatorView])
def creators(user=Depends(reader), db=Depends(db_session)):
    rows = list(db.scalars(service.scoped(Creator, user).order_by(Creator.archived, Creator.name, Creator.id)))
    return service.creator_views(db, user, rows)


@router.get('/creators/{identity}', response_model=s.MarketingCreatorView)
def creator(identity: str, user=Depends(reader), db=Depends(db_session)):
    return service.creator_views(db, user, [service.read(db, Creator, user, identity)])[0]


@router.post('/creators', response_model=s.MarketingCreatorView, status_code=201)
def create_creator(body: s.MarketingCreatorInput, user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.creator_views(db, user, [service.save_creator(db, user, body)])[0])


@router.put('/creators/{identity}', response_model=s.MarketingCreatorView)
def update_creator(identity: str, body: s.MarketingCreatorUpdate, user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.creator_views(db, user, [service.save_creator(db, user, body, identity)])[0])


@router.delete('/creators/{identity}', response_model=s.MarketingCreatorView)
def archive_creator(identity: str, version: int = Query(ge=1), user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.creator_views(db, user, [service.archive_creator(db, user, identity, version)])[0])


@router.get('/products', response_model=list[s.MarketingSku])
def products(user=Depends(reader), db=Depends(db_session)):
    query = links.sku_query(user['tenant_id']).order_by(SKU.name, SKU.id)
    targets = links.targets(db, user['tenant_id'])
    return [{'id': row.id, 'code': row.code, 'name': row.name,
             'providers': [p for p in links.PROVIDERS if (row.id, p) in targets]} for row in db.scalars(query)]


@router.get('/placements', response_model=list[s.MarketingPlacementView])
def placements(request: Request, creator_id: str | None = None, channel: s.Channel | None = None,
               sku_id: str | None = None, status: s.Status | None = None, user=Depends(reader), db=Depends(db_session)):
    rows = service.list_rows(db, user, creator_id=creator_id, channel=channel, sku_id=sku_id, status=status)
    return service.placement_views(db, user, rows, base(request))


@router.post('/placements', response_model=s.MarketingPlacementView, status_code=201)
def create_placement(request: Request, body: s.MarketingPlacementInput, user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.placement_views(db, user, [service.save_placement(db, user, body)], base(request))[0])


@router.post('/placements/bulk-status', response_model=list[s.MarketingPlacementView])
def bulk_status(request: Request, body: s.MarketingBulkStatus, user=Depends(writer), db=Depends(db_session)):
    def operation():
        rows = [service.change_placement(db, user, r.id, s.MarketingPlacementChange(version=r.version, status=body.status))
                for r in body.items]
        return service.placement_views(db, user, rows, base(request))
    return write(db, user, operation)


@router.get('/placements/{identity}', response_model=s.MarketingPlacementView)
def placement(request: Request, identity: str, user=Depends(reader), db=Depends(db_session)):
    return service.placement_views(db, user, [service.read(db, Placement, user, identity)], base(request))[0]


@router.put('/placements/{identity}', response_model=s.MarketingPlacementView)
def update_placement(request: Request, identity: str, body: s.MarketingPlacementUpdate, user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.placement_views(db, user,
        [service.save_placement(db, user, body, identity)], base(request))[0])


@router.patch('/placements/{identity}', response_model=s.MarketingPlacementView)
def change_placement(request: Request, identity: str, body: s.MarketingPlacementChange, user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.placement_views(db, user,
        [service.change_placement(db, user, identity, body)], base(request))[0])


@router.delete('/placements/{identity}', response_model=s.MarketingPlacementView)
def cancel_placement(request: Request, identity: str, version: int = Query(ge=1), user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.placement_views(db, user,
        [service.change_placement(db, user, identity, s.MarketingPlacementChange(version=version, status='cancelled'))], base(request))[0])


@router.put('/placements/{identity}/items', response_model=s.MarketingPlacementView)
def update_items(request: Request, identity: str, body: s.MarketingItemsUpdate, user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: service.placement_views(db, user,
        [service.change_items(db, user, identity, body)], base(request))[0])


@router.get('/calendar', response_model=s.MarketingCalendarView)
def calendar(request: Request, since: date, until: date, month: date, creator_id: str | None = None,
             channel: s.Channel | None = None, sku_id: str | None = None, status: s.Status | None = None,
             user=Depends(reader), db=Depends(db_session)):
    period(since, until, 62)
    return service.calendar(db, user, since, until, month.replace(day=1), base(request), creator_id=creator_id,
                            channel=channel, sku_id=sku_id, status=status)


@router.get('/week', response_model=s.MarketingWeekView)
def week(request: Request, user=Depends(reader), db=Depends(db_session)):
    day = links.today()
    yesterday = day - timedelta(days=1)
    from ...services import marketing_week, platform_core
    from ...services.explain.marketing import annotate_week
    window = platform_core.period('7d', db, user)
    upcoming, finished, placed = [], [], 0
    for row in service.list_rows(db, user):
        when = service.placement_day(row)
        if row.status != 'cancelled' and window.since <= when <= window.until:
            placed += 1
        if row.status in ('planned', 'agreed', 'published') and day <= when < day + timedelta(days=7):
            upcoming.append(row)
        elif row.status == 'published' and row.published_at is not None and when == yesterday:
            finished.append(row)
    return {'upcoming': service.placement_views(db, user, upcoming[::-1], base(request)),
            'yesterday': service.placement_views(db, user, finished, base(request)),
            'spend': annotate_week(db, user, marketing_week.spend(db, user, placed))}


@router.get('/markers', response_model=s.MarketingMarkers)
def markers(sku_id: str, since: date, until: date, user=Depends(reader), db=Depends(db_session)):
    period(since, until)
    return service.markers(db, user, sku_id, since, until)


@router.get('/expenses', response_model=s.MarketingExpensePage)
def expense_search(q: str = Query('', max_length=300), since: date | None = None, until: date | None = None,
                   placement_id: str | None = None, limit: int = Query(50, ge=1, le=250), offset: int = Query(0, ge=0),
                   user=Depends(reader), db=Depends(db_session)):
    if since and until and since > until:
        raise HTTPException(422, 'Дата начала позже даты окончания')
    if placement_id:
        service.read(db, Placement, user, placement_id)
    return expenses.search(db, user, q.strip(), since, until, limit, offset, placement_id=placement_id)


@router.post('/expenses/attach', response_model=s.MarketingConfirmed)
def attach(body: s.MarketingAttachExpense, user=Depends(writer), _finance=Depends(finance), db=Depends(db_session)):
    return write(db, user, lambda: expenses.attach(db, user, body))


@router.post('/expenses/detach', response_model=s.MarketingConfirmed)
def detach(body: s.MarketingExpensePair, user=Depends(writer), _finance=Depends(finance), db=Depends(db_session)):
    return write(db, user, lambda: expenses.detach(db, user, body.opex_entry_id, body.placement_id))


@router.post('/expenses/dismiss', response_model=s.MarketingConfirmed)
def dismiss(body: s.MarketingExpensePair, user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: expenses.dismiss(db, user, body.opex_entry_id, body.placement_id))


@router.get('/import/preview', response_model=s.MarketingImportPreview)
def import_preview(user=Depends(writer), _finance=Depends(finance), db=Depends(db_session)):
    preview, _ = expenses.import_plan(db, user)
    return {**preview, 'items': [{key: value for key, value in row.items() if key != 'version'} for row in preview['items']]}


@router.post('/import/apply', response_model=s.MarketingImportResult)
def import_apply(body: s.MarketingImportRequest, user=Depends(writer), _finance=Depends(finance), db=Depends(db_session)):
    return write(db, user, lambda: expenses.apply_import(db, user, body.preview_hash))


def link_query(db, user, *, link_id=None, sku_id=None, placement_id=None):
    query = links.query_links(user['tenant_id'])
    if link_id:
        service.read(db, ShortLink, user, link_id)
        query = query.where(ShortLink.id == link_id)
    if sku_id:
        service.read(db, SKU, user, sku_id)
        query = query.where(ShortLink.sku_id == sku_id)
    if placement_id:
        service.read(db, Placement, user, placement_id)
        query = query.where(ShortLink.placement_id == placement_id)
    return query


@router.get('/links', response_model=list[s.MarketingLinkView])
def list_links(request: Request, sku_id: str | None = None, placement_id: str | None = None,
               user=Depends(reader), db=Depends(db_session)):
    query = link_query(db, user, sku_id=sku_id, placement_id=placement_id)
    return links.views(db, list(db.scalars(query.order_by(ShortLink.created_at.desc(), ShortLink.id))), base(request))


@router.get('/links/days', response_model=list[s.MarketingClickDay])
def click_days(since: date, until: date, link_id: str | None = None, sku_id: str | None = None,
               placement_id: str | None = None, user=Depends(reader), db=Depends(db_session)):
    period(since, until)
    return links.daily(db, link_query(db, user, link_id=link_id, sku_id=sku_id, placement_id=placement_id), since, until)


@router.get('/links/xlsx', response_class=Response, responses={200: {'content': {XLSX: {'schema': {'type': 'string', 'format': 'binary'}}}}})
def xlsx(request: Request, user=Depends(reader), db=Depends(db_session)):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Короткие ссылки'
    sheet.append(['Код', 'Товар', 'Площадка', 'Размещение', 'Подпись', 'Ссылка', 'Переходы за 7 дней',
                  'Переходы за 30 дней', 'Уникальные за 30 дней', 'Активна'])
    titles = dict(db.execute(service.scoped(Placement, user).with_only_columns(Placement.id, Placement.title)).all())
    for row in list_links(request, None, None, user, db):
        sheet.append([row['code'], row['sku_name'], links.PROVIDER_NAMES[row['provider']], titles.get(row['placement_id']),
                      row['label'], row['url'], row['clicks_7'], row['clicks_30'], row['unique_30'], row['active']])
        for cell in sheet[sheet.max_row][:6]:
            if isinstance(cell.value, str):
                cell.data_type = 's'
    stream = BytesIO()
    workbook.save(stream)
    return Response(stream.getvalue(), media_type=XLSX,
                    headers={'Content-Disposition': 'attachment; filename="marketing-links.xlsx"', 'Cache-Control': 'no-store'})


@router.get('/links/{identity}/qr', response_class=Response,
            responses={200: {'content': {'image/svg+xml': {'schema': {'type': 'string'}}}}})
def qr(request: Request, identity: str, user=Depends(reader), db=Depends(db_session)):
    row = service.read(db, ShortLink, user, identity)
    widget = QrCodeWidget(links.link_url(base(request), row))
    widget.barWidth = widget.barHeight = 220
    drawing = Drawing(220, 220)
    drawing.add(widget)
    svg = re.sub(r'<!DOCTYPE[^>]*>', '', renderSVG.drawToString(drawing), count=1)
    return Response(svg, media_type='image/svg+xml',
                    headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


@router.post('/links', response_model=s.MarketingLinkView, status_code=201)
def create_link(request: Request, body: s.MarketingLinkInput, user=Depends(writer), db=Depends(db_session)):
    def operation():
        sku = db.scalar(links.sku_query(user['tenant_id']).where(SKU.id == body.sku_id))
        if sku is None:
            raise HTTPException(404, 'Товар не найден в вашей организации')
        if body.placement_id:
            service.read(db, Placement, user, body.placement_id)
        target = links.targets(db, user['tenant_id'], [sku.id]).get((sku.id, body.provider))
        if target is None:
            raise HTTPException(422, links.missing_reason(body.provider))
        row = links.create(db, user, sku.id, body.provider, target, placement_id=body.placement_id, label=body.label)
        return links.views(db, [row], base(request))[0]
    return write(db, user, operation)


@router.post('/links/catalog', response_model=s.MarketingCatalogResult)
def generate_catalog(user=Depends(writer), db=Depends(db_session)):
    return write(db, user, lambda: links.generate_catalog(db, user))


@router.delete('/links/{identity}', response_model=s.MarketingLinkView)
def deactivate_link(request: Request, identity: str, version: int = Query(ge=1), user=Depends(writer), db=Depends(db_session)):
    def operation():
        row = owned(db, ShortLink, identity, user['tenant_id'])
        claim(db, row, version)
        row.active = False
        row.deactivated_by_user = True
        log(db, user, 'marketing.link_deactivated', {'id': row.id, 'version': row.version})
        return links.views(db, [row], base(request))[0]
    return write(db, user, operation)


@router.get('/expenses/associations', response_model=dict[str, list[s.MarketingAssociation]])
def expense_associations(ids: str = Query(max_length=6700), user=Depends(reader), _finance=Depends(finance),
                         db=Depends(db_session)):
    identities = ids.split(',')
    if len(identities) > 50 or any(not identity or len(identity) > 120 for identity in identities):
        raise HTTPException(422, 'Выберите до 50 строк журнала')
    return expenses.associations(db, user, identities)
