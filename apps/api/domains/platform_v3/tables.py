"""P8 HTTP surface. Every mutation commits its audit in the same transaction."""
from ...security import effective_roles
import json
from datetime import date
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from ...ai_table_models import AITable, AITableColumn, AITableRow, AITableView, AITableCellHistory, AICellRun, AITableSourceView
from ... import ai_table_schemas as s
from ...models import now
from ...security import actor, db_session, permissions
from ...services import ai_tables as service, ai_table_ai as ai, ai_table_import as files, ai_table_costs as costs
from ...services.ai_table_sources import SOURCES, system_table

router = APIRouter(prefix='/tables', tags=['tables'])


def commit(db):
    try: db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Имя колонки или данные уже изменились') from None


@router.get('', response_model=s.TablesOut)
def listing(user=Depends(actor), db=Depends(db_session)):
    service.allowed(user)
    rows = db.scalars(select(AITable).where(AITable.tenant_id == user['tenant_id'], AITable.deleted_at.is_(None)).order_by(AITable.name, AITable.id))
    items = [service.table_out(t) for t in rows if service.can_access(t, user, db=db)]
    items.extend(service.table_out(system_table(user, 'system:' + key)) for key, (_, right, _) in SOURCES.items() if right in permissions(user))
    return {'items': items}


@router.post('', status_code=201, response_model=s.TableDetail)
def create(body: s.TableCreate, user=Depends(actor), db=Depends(db_session)):
    obj = service.create(db, user, body)
    result = service.detail(db, obj, user); commit(db); return result


@router.get('/templates', response_model=s.TableTemplatesOut)
def templates(user=Depends(actor)):
    """T24 gallery: ready tables whose source this user can read."""
    from ...services.ai_table_templates import listing
    return listing(user)


@router.post('/from-template', status_code=201, response_model=s.TableDetail)
def from_template(body: s.TableTemplateCreate, response: Response, user=Depends(actor), db=Depends(db_session)):
    """One step: table, source rows, AI columns with rules and examples, view. Same request_key → same table (200)."""
    from ...services.ai_table_templates import create as create_from
    obj, created = create_from(db, user, body)
    if not created: response.status_code = 200
    result = service.detail(db, obj, user); commit(db); return result


@router.post('/import', response_model=s.ImportPreviewOut, openapi_extra={'requestBody': {'required':True, 'content': {
    'application/octet-stream': {'schema': {'type':'string','format':'binary'}},
    'text/csv': {'schema': {'type':'string','format':'binary'}},
    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': {'schema': {'type':'string','format':'binary'}},
}}})
async def import_preview(request: Request, filename: str = Query(min_length=1, max_length=200),
                         sheet: str | None = Query(default=None, max_length=200), user=Depends(actor)):
    service.allowed(user, True)
    return files.preview(await request.body(), filename, sheet)


@router.post('/import/apply', status_code=201, response_model=s.TableDetail)
def import_apply(body: s.ImportApply, user=Depends(actor), db=Depends(db_session)):
    obj = files.apply(db, user, body)
    result = service.detail(db, obj, user); commit(db); return result


@router.get('/{identity}', response_model=s.TableDetail)
def get_table(identity: str, user=Depends(actor), db=Depends(db_session)):
    return service.detail(db, service.table(db, user, identity), user)


@router.post('/{identity}/copy', status_code=201, response_model=s.TableDetail)
def copy_source(identity: str, body: s.SourceCopy, user=Depends(actor), db=Depends(db_session)):
    from ...services.ai_table_snapshot import copy_source
    obj = copy_source(db, user, identity, body.name, body.refresh)
    result = service.detail(db, obj, user); commit(db); return result


@router.post('/{identity}/sync', response_model=s.SyncOut)
def sync_source(identity: str, user=Depends(actor), db=Depends(db_session)):
    """T24 «Обновить сейчас»: new source rows are added, source cells updated; people's and AI columns stay."""
    from ...services import ai_table_sync
    obj = service.table(db, user, identity, True, True); result = ai_table_sync.refresh(db, user, obj)
    result = {**result, 'version': obj.version}; commit(db); return result


@router.patch('/{identity}/source', response_model=s.TableDetail)
def source_settings(identity: str, body: s.SourceSettings, user=Depends(actor), db=Depends(db_session)):
    """T24: daily or manual refresh, auto-run of AI on new rows (off by default), period."""
    from ...services import ai_table_sync
    obj = service.table(db, user, identity, True, True); ai_table_sync.settings(db, user, obj, body)
    result = service.detail(db, obj, user); commit(db); return result


@router.patch('/{identity}', response_model=s.TableDetail)
def edit_table(identity: str, body: s.TableEdit, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); service.version(obj, body.version)
    if 'acl' in body.model_fields_set and body.acl.model_dump() != obj.acl and obj.owner != user['id'] and 'admin' not in effective_roles(user):
        raise HTTPException(403, 'Доступ меняет владелец таблицы или администратор')
    for key, value in body.model_dump(exclude={'version'}, exclude_unset=True).items(): setattr(obj, key, value)
    service.changed(db, user, obj, kind='table_updated')
    result = service.detail(db, obj, user); commit(db); return result


@router.delete('/{identity}', response_model=s.Ok)
def delete_table(identity: str, body: s.Version, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); service.version(obj, body.version)
    if obj.owner != user['id'] and 'admin' not in effective_roles(user): raise HTTPException(403, 'Удаляет владелец таблицы или администратор')
    obj.deleted_at = now(); service.changed(db, user, obj, kind='table_deleted'); commit(db); return {'ok': True}


@router.post('/{identity}/columns', status_code=201, response_model=s.ColumnOut)
def add_column(identity: str, body: s.ColumnCreate, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True)
    if len(service.columns(db, obj)) >= 200: raise HTTPException(422, 'Предел таблицы — 200 колонок')
    service.validate_config(db, user, obj, body)
    col = AITableColumn(tenant_id=obj.tenant_id, table_id=obj.id, **body.model_dump()); db.add(col); db.flush()
    service.ensure_children(db, obj, col)
    service.recalculate(db, user, obj); service.changed(db, user, obj, kind='column_created')
    result = service.column_out(col); commit(db); return result


@router.get('/{identity}/columns', response_model=s.ColumnsOut)
def get_columns(identity: str, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity)
    return {'items': [service.column_out(c) for c in service.columns(db, obj)]}


@router.patch('/{identity}/columns/{column_id}', response_model=s.ColumnOut)
def edit_column(identity: str, column_id: str, body: s.ColumnEdit, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); col = service.owned(db, AITableColumn, obj, column_id)
    service.version(col, body.version)
    updates = body.model_dump(exclude={'version'}, exclude_unset=True)
    current = {k:v for k,v in service.column_out(col).items() if k not in ('id','version')}
    body = s.ColumnCreate.model_validate({**current, **updates})
    if body.key != col.key: raise HTTPException(422, 'Ключ колонки неизменяемый; создайте новую колонку')
    if obj.binding and col.key in obj.binding.get('columns', {}).values() and body.type != col.type: raise HTTPException(422, 'Сначала измените привязку себестоимости')
    service.validate_config(db, user, obj, body)
    rows = list(db.scalars(select(AITableRow).where(AITableRow.table_id == obj.id, AITableRow.tenant_id == obj.tenant_id, AITableRow.deleted_at.is_(None))))
    if body.type != col.type and rows: raise HTTPException(422, 'Тип заполненной таблицы меняется через новую колонку')
    if col.type == 'link' and body.config != col.config and any(r.cells.get(col.key) for r in rows): raise HTTPException(422, 'Нельзя менять цель заполненной связи')
    candidate = AITableColumn(**body.model_dump())
    if col.type not in ('formula', 'lookup'):
        for row in rows: service.normalize(candidate, row.cells.get(col.key))
    for key, value in body.model_dump().items(): setattr(col, key, value)
    col.version += 1; db.flush(); service.ensure_children(db, obj, col)
    service.recalculate(db, user, obj); service.changed(db, user, obj, kind='column_updated')
    result = service.column_out(col); commit(db); return result


@router.delete('/{identity}/columns/{column_id}', response_model=s.Ok)
def delete_column(identity: str, column_id: str, body: s.Version, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); col = service.owned(db, AITableColumn, obj, column_id); service.version(col, body.version)
    if obj.binding and col.key in obj.binding.get('columns', {}).values(): raise HTTPException(422, 'Колонка используется в привязке себестоимости')
    col.deleted_at = now(); col.version += 1; db.flush()
    service.recalculate(db, user, obj); service.changed(db, user, obj, kind='column_deleted'); commit(db); return {'ok': True}


VIEW_FIELDS = 'id name kind filters sorts group_by hidden_columns column_widths layout version'


def source_view_target(db, user, identity, view_id=None):
    """T24: a read-only system source keeps personal views; tables.write is still needed to save one."""
    service.allowed(user, True)
    obj = service.table(db, user, identity)
    if view_id is None: return obj, None
    view = db.scalar(select(AITableSourceView).where(AITableSourceView.tenant_id == obj.tenant_id, AITableSourceView.source == obj.id,
                                                     AITableSourceView.owner == user['id'], AITableSourceView.id == view_id).with_for_update())
    if view is None: raise HTTPException(404, 'Вид не найден')
    return obj, view


@router.post('/{identity}/views', status_code=201, response_model=s.ViewOut)
def add_view(identity: str, body: s.ViewCreate, user=Depends(actor), db=Depends(db_session)):
    if identity.startswith('system:'):
        obj, _ = source_view_target(db, user, identity); service.validate_view(db, obj, body)
        if len(service.views_of(db, obj, user)) >= 50: raise HTTPException(422, 'Не больше 50 видов на источник')
        view = AITableSourceView(tenant_id=obj.tenant_id, source=obj.id, owner=user['id'], **body.model_dump()); db.add(view); db.flush()
        result = s.ViewOut(**service.present(view, VIEW_FIELDS)); commit(db); return result
    obj = service.table(db, user, identity, True, True); service.validate_view(db, obj, body)
    view = AITableView(tenant_id=obj.tenant_id, table_id=obj.id, **body.model_dump()); db.add(view); db.flush()
    service.changed(db, user, obj, kind='view_created')
    result = s.ViewOut(**service.present(view, 'id name kind filters sorts group_by hidden_columns column_widths layout version'))
    commit(db); return result


@router.get('/{identity}/views', response_model=s.ViewsOut)
def get_views(identity: str, user=Depends(actor), db=Depends(db_session)):
    return {'items': service.detail(db, service.table(db, user, identity), user)['views']}


@router.patch('/{identity}/views/{view_id}', response_model=s.ViewOut)
def edit_view(identity: str, view_id: str, body: s.ViewEdit, user=Depends(actor), db=Depends(db_session)):
    if identity.startswith('system:'):
        obj, view = source_view_target(db, user, identity, view_id); service.version(view, body.version); service.validate_view(db, obj, body)
        for key, value in body.model_dump(exclude={'version'}, exclude_unset=True).items(): setattr(view, key, value)
        view.version += 1; db.flush()
        result = service.present(view, VIEW_FIELDS); commit(db); return result
    obj = service.table(db, user, identity, True, True); view = service.owned(db, AITableView, obj, view_id); service.version(view, body.version)
    service.validate_view(db, obj, body)
    for key, value in body.model_dump(exclude={'version'}, exclude_unset=True).items(): setattr(view, key, value)
    view.version += 1; service.changed(db, user, obj, kind='view_updated')
    result = service.present(view, 'id name kind filters sorts group_by hidden_columns column_widths layout version'); commit(db); return result


@router.delete('/{identity}/views/{view_id}', response_model=s.Ok)
def delete_view(identity: str, view_id: str, body: s.Version, user=Depends(actor), db=Depends(db_session)):
    if identity.startswith('system:'):
        _, view = source_view_target(db, user, identity, view_id); service.version(view, body.version)
        db.delete(view); commit(db); return {'ok': True}
    obj = service.table(db, user, identity, True, True); view = service.owned(db, AITableView, obj, view_id); service.version(view, body.version)
    db.delete(view); service.changed(db, user, obj, kind='view_deleted'); commit(db); return {'ok': True}


def json_query(value, schema):
    try: return TypeAdapter(schema).validate_python(json.loads(value))
    except (ValueError, ValidationError): raise HTTPException(422, 'Некорректный JSON фильтра или сортировки') from None


@router.get('/{identity}/rows', response_model=s.RowsPage)
def rows(identity: str, limit: int = Query(default=100, ge=1, le=500), cursor: str | None = Query(default=None, max_length=2000),
         filters: str = Query(default='[]', max_length=10000), sorts: str = Query(default='[]', max_length=4000),
         view_id: str | None = Query(default=None, max_length=64), since: date | None = None, until: date | None = None,
         only_attention: bool = False,
         user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity)
    fs, ss = json_query(filters, list[s.Filter]), json_query(sorts, list[s.Sort])
    if len(fs) > 20 or len(ss) > 5: raise HTTPException(422, 'Слишком много фильтров или сортировок')
    if view_id:
        view = source_view_target(db, user, identity, view_id)[1] if identity.startswith('system:') else service.owned(db, AITableView, obj, view_id)
        fs = fs or [s.Filter.model_validate(f) for f in view.filters]; ss = ss or [s.Sort.model_validate(v) for v in view.sorts]
    return service.get_rows(db, user, obj, fs, ss, limit, cursor, since, until, only_attention)


@router.post('/{identity}/rows', status_code=201, response_model=s.RowsOut)
def add_rows(identity: str, body: s.RowsCreate, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); created = service.add_rows(db, user, obj, body.rows)
    cols = service.columns(db, obj)
    result = {'items': [service.row_out(db, user, obj, cols, r) for r in created], 'version': obj.version, 'change_id': service.change_id(db)}
    commit(db); return result


@router.get('/{identity}/summary', response_model=s.TableSummary)
def summary(identity: str, filters: str = Query(default='[]', max_length=10000),
            group_by: str | None = Query(default=None, max_length=64), since: date | None = None, until: date | None = None,
            user=Depends(actor), db=Depends(db_session)):
    from ...services.ai_table_summary import summary as calculate
    obj = service.table(db, user, identity)
    fs = json_query(filters, list[s.Filter])
    if len(fs) > 20: raise HTTPException(422, 'Слишком много фильтров')
    return calculate(db, user, obj, fs, group_by, since, until)


@router.delete('/{identity}/rows/{row_id}', response_model=s.Ok)
def delete_row(identity: str, row_id: str, body: s.Version, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); row = service.owned(db, AITableRow, obj, row_id); service.version(row, body.version)
    service.delete_row(db, user, obj, row)
    change = service.change_id(db); commit(db); return {'ok': True, 'change_id': change}


@router.patch('/{identity}/cells', response_model=s.RowsOut)
def patch_cells(identity: str, body: s.CellsEdit, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); modified = service.patch_cells(db, user, obj, body.edits)
    cols = service.columns(db, obj)
    result = {'items': [service.row_out(db, user, obj, cols, r) for r in modified], 'version': obj.version, 'change_id': service.change_id(db)}
    commit(db); return result


@router.get('/{identity}/history', response_model=s.HistoryOut)
def history(identity: str, row_id: str | None = None, limit: int = Query(default=100, ge=1, le=500), user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity)
    all_columns = list(db.scalars(select(AITableColumn).where(AITableColumn.tenant_id == obj.tenant_id, AITableColumn.table_id == obj.id)))
    restricted = service.restricted_columns(db, user, all_columns)
    query = select(AITableCellHistory).where(AITableCellHistory.tenant_id == obj.tenant_id, AITableCellHistory.table_id == obj.id)
    if row_id: query = query.where(AITableCellHistory.row_id == row_id)
    records = db.scalars(query.order_by(AITableCellHistory.created_at.desc(), AITableCellHistory.id).limit(limit))
    return {'items': [service.present(r, 'id row_id column_key actor before after row_version created_at change_id') for r in records if r.column_key not in restricted]}


@router.post('/{identity}/undo', response_model=s.UndoOut)
def undo(identity: str, body: s.Undo, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); result = service.undo(db, user, obj, body.change_id)
    commit(db); return result


@router.post('/{identity}/ai-estimate', response_model=s.TableAIEstimate)
def ai_estimate(identity: str, body: s.AIRun, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True)
    return ai.estimate(db, user, obj, body)


@router.post('/{identity}/ai-run', status_code=202, response_model=s.RunsOut)
def ai_run(identity: str, body: s.AIRun, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); runs = ai.enqueue(db, user, obj, body)
    result = {'items': [ai.run_out(r) for r in runs], 'deferred': sum(r.status == 'deferred' for r in runs)}
    commit(db); return result


@router.get('/{identity}/ai-runs', response_model=s.RunsOut)
def ai_runs(identity: str, status: str | None = Query(default=None, max_length=20), limit: int = Query(default=100, ge=1, le=500),
            cursor: str | None = Query(default=None, max_length=2000), batch: str | None = Query(default=None, max_length=36),
            launch: str | None = Query(default=None, max_length=36), active: bool = False, column: str | None = Query(default=None, max_length=64),
            user=Depends(actor), db=Depends(db_session)):
    """Newest first. `active` — only queued, deferred and running cells, for polling while a launch works."""
    obj = service.table(db, user, identity)
    fingerprint = service.digest([obj.id, obj.version, status, batch, launch, active, column]); offset = service.offset_cursor(cursor, fingerprint)
    query = select(AICellRun).where(AICellRun.tenant_id == obj.tenant_id, AICellRun.table_id == obj.id)
    if status: query = query.where(AICellRun.status == status)
    if active: query = query.where(AICellRun.status.in_(ai.ACTIVE))
    if batch: query = query.where(AICellRun.batch_id == batch)
    if launch: query = query.where(AICellRun.snapshot['launch'].as_string() == launch)
    all_columns = list(db.scalars(select(AITableColumn).where(AITableColumn.tenant_id == obj.tenant_id, AITableColumn.table_id == obj.id)))
    if column:
        target = next((c for c in all_columns if c.key == column or c.id == column), None)
        query = query.where(AICellRun.column_id == (target.id if target else ''))
    runs = list(db.scalars(query.order_by(AICellRun.created_at.desc(), AICellRun.id.desc()).offset(offset).limit(limit + 1)))
    restricted = service.restricted_columns(db, user, all_columns)
    hidden_ids = {c.id for c in all_columns if c.key in restricted}
    title_column = next((c for c in service.columns(db,obj) if c.type in ('text','select') and not c.hidden and c.key not in restricted),None)
    row_names = {}
    if title_column:
        for row in db.scalars(select(AITableRow).where(AITableRow.tenant_id==obj.tenant_id,AITableRow.table_id==obj.id,AITableRow.id.in_([r.row_id for r in runs]),AITableRow.deleted_at.is_(None))):
            cells,_ = service.computed(db,user,obj,service.columns(db,obj),row.cells)
            if cells.get(title_column.key) is not None: row_names[row.id] = str(cells[title_column.key])[:200]
    deferred = db.scalar(select(func.count()).select_from(AICellRun).where(AICellRun.tenant_id == obj.tenant_id, AICellRun.table_id == obj.id,
                                                                           AICellRun.status == 'deferred')) or 0
    return {'items': [{**ai.run_out(r), 'row_name':row_names.get(r.row_id), **({'output': None} if r.column_id in hidden_ids else {})} for r in runs[:limit]],
            'next_cursor': service.encode_cursor({'q': fingerprint, 'offset': offset + limit}) if len(runs) > limit else None,
            'deferred': deferred}


@router.post('/{identity}/ai-runs/accept', response_model=s.DecisionOut)
def accept(identity: str, body: s.AIDecision, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); decided, conflicts = ai.decide(db, user, obj, body)
    result = {'items': [ai.run_out(r) for r in decided], 'conflicts': conflicts, 'change_id': service.change_id(db)}
    commit(db); return result


@router.get('/{identity}/export.xlsx', response_class=Response, responses={200: {'content': {'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet': {'schema': {'type': 'string', 'format': 'binary'}}}}})
def export(identity: str, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity)
    return Response(files.export(db, user, obj), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': 'attachment; filename="slimteam-table.xlsx"'})


@router.put('/{identity}/binding', response_model=s.TableDetail)
def bind(identity: str, body: s.CostBinding, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); costs.bind(db, user, obj, body)
    result = service.detail(db, obj, user); commit(db); return result


@router.post('/{identity}/binding/preview', response_model=s.CostPreviewOut)
def cost_preview(identity: str, body: s.CostPreview, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity)
    return costs.preview(db, user, obj, body.effective_on)


@router.post('/{identity}/binding/apply', response_model=s.CostApplyOut)
def cost_apply(identity: str, body: s.CostApply, user=Depends(actor), db=Depends(db_session)):
    obj = service.table(db, user, identity, True, True); result = costs.apply(db, user, obj, body)
    commit(db); return result
