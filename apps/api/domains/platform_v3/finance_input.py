"""P14 finance writes and downloads over the existing financial services."""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, HTTPException, Response
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from ...security import require, db_session
from ...models import now
from ...services import platform_finance_input as service, cash_ledger, finance_sources, finance_sources_review
from ...services import calculation_center, platform_finance
from ...services.cash_audit import save_revision
from ...services.operations import claim
from ...services.audit import log
from ...calculation_schemas import CalculationCostInput
from ...domains import cash_ledger as ledger, finance_sources as sources_api
from ...domains.pnl import persist
from . import ops_schemas as s

from .ops_common import private_response, whole_assortment

router = APIRouter(tags=['platform-finance-input'], dependencies=[Depends(private_response), Depends(whole_assortment)])


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class FinanceFile(Input):
    filename: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=7_000_000)


class SelectedExpense(Input):
    id: str = Field(min_length=1, max_length=64)
    version: int = Field(ge=1, strict=True)


class BulkCategory(Input):
    items: list[SelectedExpense] = Field(min_length=1, max_length=100)
    category_code: str = Field(min_length=1, max_length=60)
    @model_validator(mode='after')
    def unique(self):
        if len({r.id for r in self.items}) != len(self.items):
            raise ValueError('Запись выбрана несколько раз')
        return self


class PlanInput(Input):
    version: int = Field(ge=0, strict=True)
    month: str = Field(pattern=r'^\d{4}-(0[1-9]|1[0-2])$')
    category_code: str = Field(min_length=1, max_length=60)
    amount: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


class CostFileApply(FinanceFile):
    preview_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    request_key: UUID
    effective_on: date
    note: str = Field(min_length=3, max_length=1000)


def write(db, user, operation):
    def change():
        result = operation()
        service.invalidate(db, user)
        return jsonable_encoder(result)
    return persist(db, change)


@router.post('/expenses', response_model=s.Expense, status_code=201)
def create(body: ledger.Operation, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: cash_ledger.present(cash_ledger.write(db, user, body)))


@router.post('/finance/categories', response_model=s.Data, status_code=201)
def category(body: ledger.Category, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ...services import cash_categories
    return write(db,user,lambda: cash_categories.save(db,user,body.model_dump()))


@router.delete('/expenses/{identity}', response_model=s.Data)
def delete(identity: str, version: int = Query(ge=1), confirm: bool = False,
           user=Depends(require('finance.write')), db=Depends(db_session)):
    if not confirm:
        raise HTTPException(422, 'Подтвердите удаление расхода')
    def operation():
        cash_ledger.ledger_lock(db, user['tenant_id'])
        row = cash_ledger.owned(db, user, identity)
        from ...services.pnl_period_lock import assert_entry_open
        assert_entry_open(db, user['tenant_id'], row)
        if row.source_key or row.source.get('document') or row.source.get('source_id'):
            raise HTTPException(422, 'Удаление доступно только для ручной записи')
        from ...services.expense_requests import assert_cash_editable
        assert_cash_editable(db, user['tenant_id'], identity)
        save_revision(db, user, row)
        claim(db, row, version)
        row.deleted_at = now()
        save_revision(db, user, row)
        log(db, user, 'cash.deleted', {'id': identity, 'version': row.version})
        return {'id': identity, 'version': row.version, 'deleted': True}
    return write(db, user, operation)


@router.post('/expenses/bulk-category', response_model=s.Items)
def bulk_category(body: BulkCategory, user=Depends(require('finance.write')), db=Depends(db_session)):
    from ...services.cash_categories import spec
    def operation():
        cash_ledger.ledger_lock(db, user['tenant_id'])
        category = spec(db, user['tenant_id'], body.category_code)
        if category is None:
            raise HTTPException(422, 'Статья не найдена')
        return {'items': [platform_finance.edit_expense(db, user, r.id, s.ExpensePatch(
            version=r.version, category_code=body.category_code, kind=category['kind'])) for r in sorted(body.items, key=lambda r: r.id)]}
    return write(db, user, operation)


@router.post('/finance/imports/preview', response_model=s.Data)
def import_preview(body: FinanceFile, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: jsonable_encoder(service.import_preview(db, user, body)))


@router.get('/finance/imports/{identity}', response_model=s.Data)
def import_detail(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return jsonable_encoder(service.import_detail(db, user, identity))


@router.post('/finance/imports/{identity}/apply', response_model=s.Data)
def import_apply(identity: str, body: ledger.Apply, user=Depends(require('finance.write')), db=Depends(db_session)):
    def operation():
        from ...opex_models import CashImport
        row = db.scalar(select(CashImport).where(CashImport.tenant_id == user['tenant_id'], CashImport.id == identity).with_for_update())
        if row is None:
            raise HTTPException(404, 'Импорт не найден')
        return cash_ledger.apply_import(db, user, row, body.version)
    return write(db, user, operation)


@router.post('/finance/sources', response_model=s.Data, status_code=201)
def source_create(body: sources_api.Create, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: jsonable_encoder(finance_sources.configure(db, user, body)))


@router.patch('/finance/sources/{identity}', response_model=s.Data)
def source_update(identity: str, body: sources_api.Patch, user=Depends(require('finance.write')), db=Depends(db_session)):
    # Sheets, schedule, account mapping, enable/disable; changing interpretation needs a new reviewed preview.
    return persist(db, lambda: jsonable_encoder(finance_sources.configure(db, user, body, identity)))


@router.post('/finance/sources/{identity}/sync', response_model=s.Data, status_code=202)
def source_sync(identity: str, body: sources_api.Sync, user=Depends(require('finance.write')), db=Depends(db_session)):
    return persist(db, lambda: jsonable_encoder(finance_sources.request_sync(db, user, identity, body)))


@router.get('/finance/source-runs/{identity}/preview', response_model=s.Data)
def source_preview(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return jsonable_encoder(finance_sources.preview(db, user, identity))


@router.post('/finance/source-runs/{identity}/apply', response_model=s.Data)
def source_apply(identity: str, body: sources_api.Apply, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: finance_sources_review.apply(db, user, identity, body))


@router.get('/finance/calendar', response_model=s.Data)
def calendar(months: str = Query(min_length=7, max_length=95), user=Depends(require('finance.read')), db=Depends(db_session)):
    from ...services.explain.secondary_finance import annotate_cash
    return jsonable_encoder(annotate_cash(db, user, service.plans(db, user, months)))


@router.put('/finance/plans/{identity}', response_model=s.Data)
def plan(identity: UUID, body: PlanInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: service.save_plan(db, user, identity, body))


@router.get('/costs/{identity}/history', response_model=s.Items)
def cost_history(identity: str, user=Depends(require('finance.read')), db=Depends(db_session)):
    return service.cost_history(db, user, identity)


@router.post('/costs/{identity}/versions', response_model=s.Data)
def save_cost(identity: str, body: CalculationCostInput, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: calculation_center.save_cost(db, user, identity, body))


@router.post('/finance/cost-import/preview', response_model=s.Data)
def cost_preview(body: FinanceFile, user=Depends(require('finance.write')), db=Depends(db_session)):
    return service.cost_file_preview(db, user, body)


@router.post('/finance/cost-import/apply', response_model=s.Items)
def cost_apply(body: CostFileApply, user=Depends(require('finance.write')), db=Depends(db_session)):
    return write(db, user, lambda: service.apply_cost_file(db, user, body))


class FinanceExport(Input):
    kind: Literal['pnl', 'structure', 'unit', 'expenses', 'calendar']
    months: str = Field(min_length=7, max_length=95)
    category: str | None = Field(default=None, max_length=60)
    pnl_code: str = Field(default='', max_length=60)
    review: bool | None = None
    q: str = Field(default='', max_length=200)
    entry_kind: str = Field(default='', max_length=30)
    direction: Literal['in','out',''] = 'out'
    provider: Literal['all', 'wb', 'ozon', 'ym'] = 'all'


@router.post('/finance/export', response_class=Response, responses={200: {'content': {
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def export(body: FinanceExport, view: Literal['table'] | None = None, user=Depends(require('finance.read')), db=Depends(db_session)):
    from . import finance
    from ...services import xlsx_export as xl
    from decimal import Decimal
    months = body.months.split(',')
    if not 1 <= len(months) <= 12 or len(set(months)) != len(months):
        raise HTTPException(422, 'Выберите от 1 до 12 разных месяцев')
    for month in months:
        service.pnl.month_dates(month)
    if view == 'table' and body.kind in ('pnl', 'structure'):
        from ...services.platform_table_workbooks import finance as displayed_workbook
        return displayed_workbook(db, user, body).response()
    rows = []
    if body.kind == 'pnl':
        headings, money = ['Месяц', 'Статья', 'Сумма', 'Статус', 'Знак', 'Тип строки'], {3}
        for m in platform_finance.screen(db, user, body.months, snapshots=True)['months']:
            rows += [[date.fromisoformat(m['month'] + '-01'), r['label'], r['amount'], 'Подтверждено' if r['complete'] else 'Предварительно', r['sign'], 'Статья'] for r in m['rows']]
            rows += [[date.fromisoformat(m['month'] + '-01'), r['label'], r['amount'] or (r['draft_amount'] if r['known_count'] else None), 'Подтверждено' if r['complete'] else 'Предварительно', None, 'Итог'] for r in m['totals']]
    elif body.kind == 'structure':
        headings, money = ['Месяц', 'Статья', 'Сумма', 'Доля выручки, %', 'Источник'], {3}
        for month in months:
            rows += [[date.fromisoformat(month + '-01'), r['label'], r['amount'], r.get('share'), r.get('source')] for r in finance.structure(month, user, db)['rows']]
    elif body.kind == 'unit':
        headings, money = ['Месяц', 'SKU', 'Название', 'Площадка', 'Цена', 'Себестоимость', 'Расходы', 'Прибыль', 'Маржа, %', 'Выручка месяца', 'Прибыль месяца'], {5, 6, 7, 8, 10, 11}
        for month in months:
            rows += [[date.fromisoformat(month + '-01'), *[r.get(k) for k in ('code', 'name', 'provider', 'price', 'unit_cost', 'expenses', 'profit', 'margin')], r.get('actual', {}).get('revenue'), r.get('actual', {}).get('profit')]
                for r in finance.unit(month, user, db)['sources']['items'] if (body.provider == 'all' or r.get('provider') == body.provider)
                and body.q.casefold() in (str(r.get('code', '')) + ' ' + str(r.get('name', ''))).casefold()]
    elif body.kind == 'expenses':
        headings, money = ['Дата платежа', 'Месяц начисления', 'Контрагент', 'Статья', 'Сумма', 'Комментарий', 'План', 'Направление', 'Назначение'], {5}
        if view == 'table': headings[6] = 'Статус'
        for month in months:
            offset = 0
            while True:
                result = platform_finance.expenses(db, user, month, body.category, body.review, offset, 100, body.q, body.entry_kind, body.direction, body.pnl_code)
                rows += [[date.fromisoformat(r['paid_on']), date.fromisoformat(r['period']), r['counterparty'], r['category'], Decimal(r['amount']) if view == 'table' else Decimal(r['amount']) * (1 if r.get('direction') == 'in' else -1), r['note'], ('Требуют проверки' if r['review'] else 'Проверены') if view == 'table' else r['planned'], 'Приход' if r.get('direction') == 'in' else 'Расход', xl.human(r.get('kind'))] for r in result['items']]
                xl.check_rows(len(rows))
                if not result['has_more']:
                    break
                offset += 100
    else:
        headings, money = ['Месяц', 'Назначение', 'План', 'Факт'], {3, 4}
        rows = [[date.fromisoformat(r['month'] + '-01'), r['kind'], r['plan'], r['actual']] for r in service.plans(db, user, body.months)['matrix']]
    titles = {'pnl': 'P&L', 'structure': 'Структура расходов', 'unit': 'Юнит-экономика', 'expenses': 'Журнал расходов', 'calendar': 'План ДДС'}
    period = f'{min(months)}_{max(months)}' if len(months) > 1 else months[0]
    content = service.workbook(db, user, titles[body.kind], headings, rows, money,
        {'Период': body.months, 'Основание': 'Данные витрины платформы, текущие права пользователя'},
        filename=xl.filename('финансы', titles[body.kind], period), filters=body.model_dump(mode='json'), table_view=view == 'table')
    return content.response()
