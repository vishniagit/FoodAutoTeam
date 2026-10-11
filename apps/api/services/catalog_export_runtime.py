"""Read-only consistent, permission-scoped catalog export projections."""
from datetime import timezone
from decimal import Decimal
import hashlib
import json
from xml.sax.saxutils import escape

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..food_models import FoodSpecification
from ..models import SKU, now
from ..security import permissions
from ..workspace_models import BundleComponent, ProductLink
from .catalog_export import FIELDS
from .catalog_extended_export import BOM_FIELDS, FOOD_FIELDS, LINK_FIELDS, MAX_BYTES, MAX_ROWS, _text, workbook

FORMAT = 'catalog-extended-v1'
LIMITATIONS = ['registered_facts_not_external_verification', 'direct_components_not_recursive_BOM',
               'food_user_facts_not_legal_compliance_proof', 'stateless_preview_not_retained_history']


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def primitive(value):
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise HTTPException(422, 'Недопустимое числовое значение источника')
        return format(value, 'f')
    return value


def read_sources(engine, user, body):
    rights = permissions(user)
    if 'catalog.read' not in rights or body.include_cost and 'finance.read' not in rights:
        raise HTTPException(403, 'Недостаточно прав для выбранных полей')
    selected = {item.sku_id: item.version for item in body.items}
    tenant = user['tenant_id']
    budget = [16384]
    counts = [0]

    def collect(db, query, fields):
        rows = []
        result = db.execute(query.limit(MAX_ROWS - counts[0] + 1), execution_options={'yield_per': 64})
        try:
            for row in result:
                if counts[0] >= MAX_ROWS:
                    raise HTTPException(422, 'Общий предел источников — 5000 строк; сократите выбор')
                record = {key: primitive(row._mapping[key]) for key in fields}
                try:
                    for value in record.values():
                        budget[0] += len(escape(_text(value)).encode('utf-8')) + 256
                except (TypeError, ValueError) as exc:
                    raise HTTPException(422, str(exc)) from None
                if budget[0] > MAX_BYTES:
                    raise HTTPException(422, 'Источники превышают безопасный размер выгрузки; сократите выбор')
                counts[0] += 1
                rows.append(record)
        finally:
            result.close()
        return rows

    # Authentication's Session has already read session/employee records. Use
    # a fresh connection so isolation is set before any source SELECT.
    with engine.connect() as connection:
        if connection.dialect.name == 'postgresql':
            connection = connection.execution_options(isolation_level='REPEATABLE READ')
        with connection.begin():
            if connection.dialect.name == 'sqlite':
                # sqlite3 legacy transaction mode does not BEGIN for SELECT.
                connection.exec_driver_sql('BEGIN')
            elif connection.dialect.name == 'postgresql':
                connection.execute(text('SET TRANSACTION READ ONLY'))
            with Session(bind=connection) as db:
                product_fields = [key for key, _ in FIELDS] + (['cost'] if body.include_cost else [])
                products = collect(db, select(*(getattr(SKU, key) for key in product_fields)).where(
                    SKU.tenant_id == tenant, SKU.id.in_(selected)).order_by(SKU.id), product_fields)
                if len(products) != len(selected):
                    raise HTTPException(404, 'Выбранные товары недоступны в вашей организации')
                if any(row['version'] != selected[row['id']] for row in products):
                    raise HTTPException(409, 'Каталог изменился; обновите выбранные товары')
                link_fields = ['id', *[key for key, _ in LINK_FIELDS]]
                links = collect(db, select(*(getattr(ProductLink, key) for key in link_fields)).where(
                    ProductLink.tenant_id == tenant, ProductLink.sku_id.in_(selected)).order_by(ProductLink.id), link_fields)
                component_fields = ['bundle_id', 'component_id', 'quantity']
                components = collect(db, select(*(getattr(BundleComponent, key) for key in component_fields)).where(
                    BundleComponent.tenant_id == tenant, BundleComponent.bundle_id.in_(selected)).order_by(
                        BundleComponent.bundle_id, BundleComponent.component_id), component_fields)
                # Do not silently hide broken/foreign child references through
                # an inner join. Resolve every direct child within this tenant.
                component_ids = {row['component_id'] for row in components}
                facts = db.execute(select(SKU.id, SKU.code, SKU.name, SKU.version).where(
                    SKU.tenant_id == tenant, SKU.id.in_(component_ids)).order_by(SKU.id)).all() if component_ids else []
                if len(facts) != len(component_ids):
                    raise HTTPException(409, 'Источник комплектности недоступен; проверьте связи компонентов')
                children = {row.id: row for row in facts}
                for row in components:
                    child = children[row['component_id']]
                    row.update(component_code=child.code, component_name=child.name, component_version=child.version)
                    for value in (child.code, child.name):
                        try:
                            budget[0] += len(escape(_text(value)).encode('utf-8')) + 256
                        except ValueError as exc:
                            raise HTTPException(422, str(exc)) from None
                    if budget[0] > MAX_BYTES:
                        raise HTTPException(422, 'Источники превышают безопасный размер выгрузки')
                food_fields = [key for key, _ in FOOD_FIELDS]
                food = collect(db, select(*(getattr(FoodSpecification, key) for key in food_fields)).where(
                    FoodSpecification.tenant_id == tenant, FoodSpecification.sku_id.in_(selected)).order_by(
                        FoodSpecification.sku_id), food_fields)
    frozen = {'format_version': FORMAT, 'include_cost': body.include_cost, 'products': products,
              'links': links, 'components': components, 'food': food}
    source_hash = digest(frozen)
    as_of = now().astimezone(timezone.utc).isoformat()
    # Pure writer validates the complete file bound even for previews; no file
    # or business write occurs. The timestamp labels this read, not the preview.
    try:
        data = workbook(products, links, components, food, {'format_version': FORMAT, 'as_of': as_of,
            'source_hash': source_hash, 'selection_count': len(products)}, include_cost=body.include_cost)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    response = {'format_version': FORMAT, 'as_of': as_of, 'source_hash': source_hash,
        'preview_hash': digest({'tenant': tenant, 'source_hash': source_hash, 'include_cost': body.include_cost}),
        'items': [{'sku_id': row['id'], 'version': row['version']} for row in products],
        'component_versions': [{'sku_id': key, 'version': row.version} for key, row in sorted(children.items())],
        'food_versions': [{'sku_id': row['sku_id'], 'version': row['version']} for row in food],
        'counts': {'products': len(products), 'links': len(links), 'direct_components': len(components), 'food': len(food), 'total': counts[0]},
        'include_cost': body.include_cost, 'limits': {'skus': 500, 'source_rows': MAX_ROWS, 'xlsx_bytes': MAX_BYTES},
        'limitations': LIMITATIONS, 'external_writes': 0}
    return response, data
