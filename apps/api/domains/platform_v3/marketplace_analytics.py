"""Tenant-scoped read models for Reports → Marketplaces."""
from datetime import date, datetime
from io import BytesIO
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from ...marketplace_analytics_models import MarketplaceAnalyticsSnapshot as Snapshot
from ...marketplace_work_models import MarketplaceAccount as Account
from ...models import now
from ...security import actor, db_session, require
from ...services import marketplace_analytics_reconciliation as reconciliation
from ...services import marketplace_analytics_worker as store
from ...services.audit import log
from ...services.marketplace_analytics import analytics_access, analytics_views, snapshot_display, SOURCE_LABELS
from ...services.marketplace_analytics_columns import columns, column, METRICS, SECTION_LABELS, section_columns, CODE_LABELS
from ...services.marketplace_analytics_rules import PARAMS, PARAMS_VERSION

router = APIRouter(prefix='/reports/marketplace-analytics')
Provider = Literal['wb', 'ozon']
View = Literal['dashboard', 'drivers', 'replenishment', 'forecast', 'abcxyz', 'scenarios', 'reconciliation']
Cell = int | float | str | None
XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


class Option(BaseModel):
    key: str
    label: str


class Sources(BaseModel):
    items: list[Option]


class Column(Option):
    kind: Literal['text', 'number', 'money', 'percent', 'percent_per_day', 'date']
    group: str


class Section(Option):
    columns: list[Column]
    rows: list[dict[str, Cell]]


class Metric(Option):
    value: Cell
    kind: str
    delta: float | None = None
    delta_unit: Literal['percent', 'points'] = 'percent'


class MetricGroup(Option):
    items: list[Metric]


class ComparisonColumn(BaseModel):
    sheet: str
    block: str
    column: str
    matched: int
    checked: int
    ratio: float | None


class Difference(BaseModel):
    sheet: str
    block: str
    sku: str
    sku_id: str | None
    column: str
    actual: Cell
    expected: Cell
    difference: float | None


class MissingRow(BaseModel):
    sheet: str
    block: str
    sku: str
    name: str | None
    missing_in: Literal['sheet', 'platform']
    reason: str


class ControlOutput(BaseModel):
    sheet_id: str
    enabled: bool
    last_run_at: datetime | None
    last_error: str | None
    version: int


class ControlInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    sheet_id: str = Field(pattern=r'^[A-Za-z0-9_-]{10,120}$')
    enabled: bool
    version: int = Field(ge=1)


class SnapshotOutput(BaseModel):
    provider: Provider
    view: View
    dates: list[date]
    snapshot_date: date | None
    computed_at: datetime | None
    params_version: int
    params: dict
    stock_history_days: int | None = None
    columns: list[Column]
    rows: list[dict[str, Cell]]
    sections: list[Section]
    metric_groups: list[MetricGroup]
    labels: dict[str, str]
    reason: str | None
    queued: bool
    views: list[Option]
    control: ControlOutput | None = None
    matches: list[ComparisonColumn] = []
    differences: list[Difference] = []
    missing: list[MissingRow] = []


class Queued(BaseModel):
    queued: bool
    requested_at: datetime


class UrgentItem(BaseModel):
    provider: Provider
    sku_id: str | None
    name: str
    quantity: int
    days_to_oos: float | None
    identity: str


class Urgent(BaseModel):
    items: list[UrgentItem]


def control_wire(row, provider):
    return dict(sheet_id=row.sheet_id if row else store.SHEET_IDS[provider], enabled=row.enabled if row else False,
                last_run_at=store.utc(row.last_run_at) if row and row.last_run_at else None,
                last_error=row.last_error if row else None, version=row.version if row else 1)


def allowed_view(user, provider, view):
    analytics_access(user, 'marketplace_reports.read')
    if view == 'reconciliation':
        analytics_access(user, 'integrations.read')
    if view == 'scenarios' and provider != 'ozon':
        raise HTTPException(404, 'Сценарии доступны для Ozon')


def metrics(summary):
    from ...services.marketplace_analytics_columns import number_format
    names = {'kpi': 'Показатели', 'dynamics': 'Динамика продаж к прошлому периоду', 'pricing': 'Цены',
             'trend': 'Тренд выручки · формула платформы', 'normalized_trend': 'Нормализованный тренд · формула платформы',
             'recovery': 'Восстановление наличия'}
    groups = []
    for key, label in names.items():
        if key not in summary:
            continue
        items = []
        for metric, value in summary[key].items():
            if metric.endswith('_delta_pp'):
                continue
            kind = 'percent' if key == 'dynamics' else number_format(metric)
            delta = summary[key].get(metric + '_delta_pp') if key.endswith('trend') else (
                summary.get('changes' if key == 'kpi' else 'pricing_changes', {}).get(metric) if key in ('kpi', 'pricing') else None)
            items.append(dict(key=metric, label=METRICS.get(metric, metric), value=value, kind=kind,
                              delta=delta, delta_unit='points' if key.endswith('trend') else 'percent'))
        groups.append(dict(key=key, label=label, items=items))
    return groups


@router.get('/sources', response_model=Sources)
def marketplace_analytics_sources(user=Depends(require('marketplace_reports.read'))):
    analytics_access(user, 'marketplace_reports.read')
    return {'items': [dict(key=f'mp_analytics:{provider}:{key}', label=f'{SOURCE_LABELS[provider]} — {label}')
                      for provider in PARAMS for key, label in analytics_views(provider).items()]}


@router.get('/urgent', response_model=Urgent)
def marketplace_analytics_urgent(user=Depends(require('marketplace_reports.read')), db=Depends(db_session)):
    analytics_access(user, 'marketplace_reports.read')
    items = []
    for provider in PARAMS:
        row = store.latest(db, user['tenant_id'], provider, 'replenishment')
        rows, _ = snapshot_display(db, user['tenant_id'], row)
        for entry in rows:
            qty = entry.get('recommended_qty' if provider == 'wb' else 'final_recommended_qty')
            if entry.get('buy_decision') not in ('URGENT_BUY', 'BUY NOW') or not qty:
                continue
            items.append(dict(provider=provider, sku_id=entry.get('sku_id'), name=entry['name'], quantity=qty,
                              days_to_oos=entry.get('days_to_oos'), identity=entry['row_key']))
    return {'items': sorted(items, key=lambda r: r['days_to_oos'] if r['days_to_oos'] is not None else 10**9)[:5]}


@router.get('/{provider}/snapshot', response_model=SnapshotOutput)
def marketplace_analytics_snapshot(provider: Provider, view: View = 'dashboard', snapshot_date: date | None = None,
                                    user=Depends(actor), db=Depends(db_session)):
    allowed_view(user, provider, view)
    tenant = user['tenant_id']
    ctl = store.control(db, tenant, provider)
    available = list(db.scalars(select(Snapshot.snapshot_date).where(*store.scope(Snapshot, tenant, provider),
                    Snapshot.view == 'dashboard').order_by(Snapshot.snapshot_date.desc()).limit(store.RETENTION_DAYS)))
    day = snapshot_date or (available[0] if available else None)
    row = store.latest(db, tenant, provider, view, day)
    rows, summary = snapshot_display(db, tenant, row)
    sections = {**summary.get('sections', {})}
    if 'driver_summary' in summary:
        sections = {'driver_summary': summary['driver_summary'], **sections}
    display_columns = columns(provider, view)
    if view == 'replenishment':
        extra = ('next_inbound_qty', 'next_eta_date') if provider == 'wb' else ('inbound_without_eta',)
        display_columns.extend(column(provider, key) for key in extra)
    if view == 'reconciliation':
        keys = dict.fromkeys(item['column'] for item in summary.get('columns', []))
        display_columns = [column(provider, key) for key in keys]
    specs = section_columns(provider)
    from ...security import permissions
    views = analytics_views(provider)
    if 'integrations.read' in permissions(user):
        views = {**views, 'reconciliation': 'Сверка с таблицей'}
    reason = None
    if not row:
        reason = ('Нет сверки за выбранную дату' if view == 'reconciliation' else
                  'Нет снимка за выбранную дату' if snapshot_date else 'Ожидается полный день продаж площадки')
    return dict(provider=provider, view=view, dates=available, snapshot_date=row.snapshot_date if row else day,
                computed_at=store.utc(row.computed_at) if row else None, params_version=row.params_version if row else PARAMS_VERSION,
                params=summary.get('parameters', PARAMS[provider]), stock_history_days=summary.get('stock_history_days'),
                columns=display_columns, rows=rows, labels=CODE_LABELS,
                sections=[dict(key=k, label=SECTION_LABELS[k], columns=[column(provider, c) for c in specs[k]], rows=values)
                          for k, values in sections.items()], metric_groups=metrics(summary), reason=reason,
                views=[dict(key=k, label=v) for k, v in views.items()], queued=bool(ctl and ctl.requested_at),
                control=control_wire(ctl, provider) if view == 'reconciliation' else None,
                matches=summary.get('columns', []), differences=summary.get('differences', []), missing=summary.get('missing', []))


@router.get('/{provider}/xlsx', responses={200: {'content': {XLSX: {'schema': {'type': 'string', 'format': 'binary'}}}}}, response_class=Response)
def marketplace_analytics_xlsx(provider: Provider, view: View = 'dashboard', snapshot_date: date | None = None,
                                user=Depends(actor), db=Depends(db_session)):
    allowed_view(user, provider, view)
    row = store.latest(db, user['tenant_id'], provider, view, snapshot_date)
    if row is None:
        raise HTTPException(404, 'Снимок не найден')
    stream = BytesIO()
    rows, summary = snapshot_display(db, user['tenant_id'], row)
    reconciliation.export(provider, view, rows, summary, stream)
    return Response(stream.getvalue(), media_type=XLSX,
                    headers={'Content-Disposition': f'attachment; filename="{provider}-{view}-{row.snapshot_date}.xlsx"'})


@router.post('/{provider}/recompute', response_model=Queued, status_code=202)
def marketplace_analytics_recompute(provider: Provider, user=Depends(require('marketplace_reports.sync')), db=Depends(db_session)):
    analytics_access(user, 'marketplace_reports.sync', write=True)
    tenant = user['tenant_id']
    if not db.scalar(select(Account.id).where(*store.scope(Account, tenant, provider)).limit(1)):
        raise HTTPException(409, 'Кабинет площадки ещё не подключён')
    row = store.control(db, tenant, provider, create=True)
    if row.requested_at is None:
        row.requested_at = now()
        log(db, user, 'marketplace.analytics_requested', {'provider': provider})
    wire = {'queued': True, 'requested_at': store.utc(row.requested_at)}
    db.commit()
    return wire


@router.put('/{provider}/control', response_model=ControlOutput)
def marketplace_analytics_update_control(provider: Provider, body: ControlInput, user=Depends(require('integrations.write')), db=Depends(db_session)):
    analytics_access(user, 'integrations.write', write=True)
    row = store.control(db, user['tenant_id'], provider, create=True)
    if body.version != row.version:
        raise HTTPException(409, 'Настройки уже изменились')
    if (row.enabled, row.sheet_id) != (body.enabled, body.sheet_id):
        row.enabled, row.sheet_id = body.enabled, body.sheet_id
        row.last_error = row.last_run_at = None
        row.version += 1
        log(db, user, 'marketplace.analytics_control_updated', {'provider': provider, 'enabled': row.enabled, 'version': row.version})
    wire = control_wire(row, provider)
    db.commit()
    return wire
