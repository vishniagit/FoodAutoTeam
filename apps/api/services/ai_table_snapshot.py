"""Bounded private snapshots through the existing import/creation services."""
from datetime import timedelta
from fastapi import HTTPException
from ..ai_table_models import AITableColumn
from ..ai_table_schemas import TableCreate, ImportApply
from . import ai_tables as tables, ai_table_sources as sources, ai_table_import as files
from .cash_ledger import can_payroll
from .marketplace_reports import today


def copy_source(db, user, identity, name):
    tables.allowed(user, True)
    if identity not in ('system:products', 'system:sales', 'system:expenses'):
        raise HTTPException(422, 'Можно скопировать товары, продажи или расходы')
    source = tables.table(db, user, identity)
    key = identity.removeprefix('system:')
    until = today(); since = until - timedelta(days=89)
    cols = sources.system_columns(source, db)
    # Do not materialize a financial field for a reader without that right.
    if key == 'products' and 'finance.read' not in sources.permissions(user):
        cols = [c for c in cols if c.key != 'cost']
    financial = key == 'expenses' or any(c.key == 'cost' for c in cols)
    # Whole-table financial boundary also protects derived AI values and copied text.
    permission = 'finance.read' if financial else sources.SOURCES[key][1]
    raw, cursor = [], None
    while True:
        page = sources.get_rows(db, user, source, [], [], 500, cursor, since, until)
        raw.extend({'cells': {c.key: r['cells'].get(c.key) for c in cols}} for r in page['items'])
        if len(raw) > tables.CAP: raise HTTPException(422, f'Источник больше {tables.CAP} строк; снимок не создан')
        cursor = page['next_cursor']
        if not cursor: break
    definitions = [{k: v for k, v in tables.column_out(c).items() if k not in ('id', 'version')} for c in cols]
    if raw:
        payload = dict(filename=source.name, sheet='Снимок', sheets=['Снимок'], header_row=1,
                       columns=definitions, rows=raw)
        # Hash exactly the validated import contract (including defaults).
        from ..ai_table_schemas import ImportData
        preview = ImportData.model_validate(payload)
        obj = files.apply(db, user, ImportApply(name=name, preview=preview, preview_hash=tables.digest(preview.model_dump())))
    else:
        obj = tables.create(db, user, TableCreate(name=name))
        for col in definitions: db.add(AITableColumn(tenant_id=obj.tenant_id, table_id=obj.id, **col))
        db.flush()
    obj.description = f'Снимок «{source.name}» на {until:%d.%m.%Y}; период {since:%d.%m.%Y}–{until:%d.%m.%Y}'
    obj.binding = {'target': 'source_snapshot', 'source': identity, 'permissions': list(dict.fromkeys([sources.SOURCES[key][1], permission])),
                   'payroll': key == 'expenses' and can_payroll(db, user), 'since': str(since), 'until': str(until)}
    tables.changed(db, user, obj, kind='source_copied')
    return obj
