"""P15 catalog orchestration. No marketplace transports or new tables."""
import base64
from datetime import timezone, timedelta
from io import BytesIO
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, func, tuple_
from sqlalchemy.exc import IntegrityError

from ..models import SKU, Audit, now
from ..marketplace_work_models import MarketplaceOffer as Offer
from ..workspace_models import ImportBatch, QualityDocument
from ..workspace_v2_models import WorkspaceProductDetail
from ..domains import catalog, food_specs, marketplace_work, product_documents
from . import core_field_provenance, sku_attributes
from .audit import log
from .operations import claim, exception_task, owned
from .catalog_code_reservation import guard_codes, writer_lease


def choices(db, user, q='', offset=0):
    query = catalog.catalog_read_query(db, user).where(SKU.status != 'archived')
    if q:
        query = query.where(SKU.name.ilike('%'+q+'%') | SKU.code.ilike('%'+q+'%'))
    rows = list(db.scalars(query.order_by(SKU.name, SKU.id).offset(offset).limit(101)))
    return {'items': [{'id': s.id, 'code': s.code, 'name': s.name, 'version': s.version} for s in rows[:100]],
            'has_more': len(rows) > 100}


def offers(db, user, q='', offset=0):
    page = marketplace_work.read_offers(db, user, q=q, offset=offset)
    ids = {s['id'] for row in page['items'] for s in row['suggestions']}
    versions = dict(db.execute(select(SKU.id, SKU.version).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(ids))).all())
    for row in page['items']:
        row['suggestions'] = [{**s, 'version': versions[s['id']]} for s in row['suggestions'] if s['id'] in versions]
    return page


def map_batch(db, user, body):
    from . import facts_v3
    facts_v3.lock(db, user['tenant_id'])
    ids = [row.offer_id for row in body.items]
    if len(set(ids)) != len(ids): raise HTTPException(422, 'Предложение повторяется')
    try:
        result = [marketplace_work.save_mapping(row.offer_id, row, user, db, commit=False) for row in sorted(body.items, key=lambda r: r.offer_id)]
        refresh_mapping_facts(db, user, ids)
        db.commit()
        return {'items': result}
    except Exception:
        db.rollback()
        raise


def unlink(db, user, identity, version, *, commit=True):
    from . import facts_v3
    facts_v3.lock(db, user['tenant_id'])
    offer = owned(db, Offer, identity, user['tenant_id'])
    before = offer.sku_id
    claim(db, offer, version)
    offer.sku_id, offer.unit_factor, offer.packaging, offer.confirmed_by = None, None, None, None
    exception_task(db, user['tenant_id'], 'marketplace_mapping', offer.id,
                   'Сопоставить предложение '+(offer.name or offer.external_sku), 'marketplace_manager')
    log(db, user, 'marketplace.offer_unlinked', {'offer_id': identity, 'before_sku_id': before, 'version': offer.version})
    if commit:
        refresh_mapping_facts(db, user, [identity])
        db.commit()
    return {'ok': True, 'version': offer.version}


def unlink_batch(db, user, body):
    from . import facts_v3
    facts_v3.lock(db, user['tenant_id'])
    if len({row.offer_id for row in body.items}) != len(body.items):
        raise HTTPException(422, 'Предложение повторяется')
    try:
        result = [unlink(db, user, row.offer_id, row.version, commit=False) for row in sorted(body.items, key=lambda r: r.offer_id)]
        refresh_mapping_facts(db, user, [row.offer_id for row in body.items])
        db.commit()
        return {'items': result}
    except Exception:
        db.rollback()
        raise


def create_from_offer(db, user, identity, body):
    from . import facts_v3
    facts_v3.lock(db, user['tenant_id'])
    writer_lease(db)
    guard_codes(db, user['tenant_id'], [body.product.code])
    offer = owned(db, Offer, identity, user['tenant_id'])
    if offer.version != body.version or offer.sku_id:
        raise HTTPException(409, 'Предложение уже изменилось. Обновите список')
    # An existing marketplace offer enters the working catalog, as in the
    # established assortment importer; this does not publish a marketplace card.
    sku = SKU(id=str(uuid4()), tenant_id=user['tenant_id'], status='active', **body.product.model_dump())
    try:
        db.add(sku)
        db.flush()
        log(db, user, 'catalog.created', {'id': sku.id, 'code': sku.code, 'offer_id': identity})
        marketplace_work.save_mapping(identity, marketplace_work.Mapping(version=body.version, sku_id=sku.id,
            sku_version=sku.version, packaging=body.packaging, unit_factor=body.unit_factor), user, db, commit=False)
        refresh_mapping_facts(db, user, [identity])
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Артикул или штрихкод уже используется') from None
    return {'id': sku.id, 'code': sku.code, 'name': sku.name, 'version': sku.version}


def refresh_mapping_facts(db, user, identities):
    """Rebuild the existing P9 projection before the mapping transaction commits.

    Retagging fact.sku_id alone would retain the old SKU's cost/profit and is
    incorrect for packaging changes. The canonical money_v2 materializer owns
    all amounts, completeness and monthly source selection.
    """
    from . import facts_v3
    from ..report_models import FactSKUDay
    from ..marketplace_work_models import MarketplaceFact
    db.flush()
    keys = list(db.execute(select(Offer.account_id, Offer.external_sku).where(
        Offer.tenant_id == user['tenant_id'], Offer.id.in_(identities))))
    if not keys: return
    bounds = []
    for model, external in ((FactSKUDay, FactSKUDay.offer), (MarketplaceFact, MarketplaceFact.external_sku)):
        query = select(func.min(model.day), func.max(model.day)).where(model.tenant_id == user['tenant_id'],
            tuple_(model.account_id, external).in_([tuple(key) for key in keys]))
        if model is MarketplaceFact: query = query.where(model.kind.in_(['sales', 'finance', 'orders']))
        since, until = db.execute(query).one()
        if since is not None: bounds.append((since, until))
    if not bounds: return
    cursor, until = min(row[0] for row in bounds), max(row[1] for row in bounds)
    while cursor <= until:
        end = min(cursor + timedelta(days=732), until)
        facts_v3.rebuild(db, user['tenant_id'], cursor, end)
        cursor = end + timedelta(days=1)


def history(db, user, identity):
    owned(db, Offer, identity, user['tenant_id'])
    rows = list(db.scalars(select(Audit).where(Audit.tenant_id == user['tenant_id'],
        Audit.action.in_(['marketplace.offer_linked', 'marketplace.offer_unlinked', 'assortment.offer_confirmed', 'assortment.offer_linked']),
        Audit.detail['offer_id'].as_string() == identity).order_by(Audit.created_at.desc(), Audit.id.desc()).limit(101)))
    targets = {r.detail.get('sku_id') or r.detail.get('before_sku_id') for r in rows}
    labels = {s.id: s.code+' · '+s.name for s in db.scalars(select(SKU).where(SKU.tenant_id == user['tenant_id'], SKU.id.in_(targets)))}
    from ..workspace_models import Employee
    names = dict(db.execute(select(Employee.subject, Employee.name).where(Employee.tenant_id == user['tenant_id'], Employee.subject.in_([r.actor for r in rows]))).all())
    return {'items': [{'at': r.created_at, 'actor': names.get(r.actor, 'Система' if r.actor.startswith('system') else r.actor), 'action': r.action, 'detail': r.detail,
        'sku_label': labels.get(r.detail.get('sku_id') or r.detail.get('before_sku_id'))} for r in rows[:100]], 'has_more': len(rows) > 100}


def data(db, user, identity):
    sku = food_specs.owned_sku(db, identity, user['tenant_id'])
    detail = db.scalar(select(WorkspaceProductDetail).where(WorkspaceProductDetail.tenant_id == user['tenant_id'], WorkspaceProductDetail.sku_id == sku.id))
    provenance = []
    for key, config in core_field_provenance.KEYS.items():
        binding = core_field_provenance.current(db, user, identity, key)['binding']
        provenance.append({'field_key': key, 'label': config[0], 'source': core_field_provenance.SOURCES.get(binding['source_system']),
            'reference': binding['source_ref'], 'current': binding['source_current']})
    attrs = []
    for key, config in sku_attributes.KEYS.items():
        row = sku_attributes.row(db, user, identity, key)
        attrs.append({**config, **(sku_attributes.present(row, sku) if row else sku_attributes.missing(key)),
            'owner_role': config['owner_role'], 'may_write': bool(set(user['roles']) & {config['owner_role'], 'head', 'admin'})})
    return {'core': {**{k: getattr(sku, k) for k in ('id', 'code', 'name', 'category', 'brand', 'ean', 'status', 'version')},
                     'is_bundle': bool(detail and detail.is_bundle)},
            'spec': {k: v for k, v in food_specs.presentation(food_specs.owned_spec(db, identity, user['tenant_id']), sku).items() if k in food_specs.SpecInput.model_fields},
            'provenance': provenance, 'attributes': attrs}


def documents(db, user, sku=None, expiring=False, offset=0):
    query = select(QualityDocument, SKU.name).join(SKU, (SKU.id == QualityDocument.sku_id) & (SKU.tenant_id == QualityDocument.tenant_id)).where(QualityDocument.tenant_id == user['tenant_id'])
    if sku: query = query.where(QualityDocument.sku_id == sku)
    if expiring:
        from datetime import timedelta
        query = query.where(QualityDocument.valid_until <= now().date()+timedelta(days=60))
    rows = db.execute(query.order_by(QualityDocument.valid_until, QualityDocument.id).offset(offset).limit(101)).all()
    return {'items': [{**{k: getattr(r, k) for k in ('id', 'sku_id', 'kind', 'number', 'valid_from', 'valid_until', 'file_ref')},
        'sku_name': name, 'revision': product_documents.revision(r), 'days_remaining': (r.valid_until-now().date()).days} for r, name in rows[:100]], 'has_more': len(rows) > 100}


def import_history(db, user, offset=0):
    rows = list(db.scalars(select(ImportBatch).where(ImportBatch.tenant_id == user['tenant_id'],
        ImportBatch.stream == 'catalog:xlsx-staging').order_by(ImportBatch.created_at.desc(), ImportBatch.id.desc()).offset(offset).limit(51)))
    return {'items': [{'id': r.id, 'at': r.created_at, 'rows': r.row_count, 'result': r.payload.get('result', {})} for r in rows[:50]], 'has_more': len(rows) > 50}


def extended_export(db, user, body):
    from .catalog_export_runtime import frozen_session
    with frozen_session(db.get_bind()) as source:
        return _extended_export(source, user, body)


def _extended_export(db, user, body):
    """Use the core's frozen-source checks; normalize its workbook for W3."""
    from ..domains.catalog_extended_export import ExportInput, Selection
    from openpyxl import load_workbook
    from .catalog_export_runtime import read_sources
    from .catalog_extended_export import MAX_BYTES
    query = catalog.catalog_read_query(db, user).order_by(SKU.id)
    if len(set(body.ids)) != len(body.ids): raise HTTPException(422, 'Товар повторяется')
    if body.ids: query = query.where(SKU.id.in_(body.ids))
    rows = list(db.scalars(query.limit(501)))
    if body.ids and len(rows) != len(body.ids): raise HTTPException(404, 'Товар недоступен')
    if not rows: raise HTTPException(422, 'Нет товаров для выгрузки')
    if len(rows) > 500: raise HTTPException(422, 'Выберите не больше 500 товаров')
    source, original = read_sources(db.get_bind(), user, ExportInput(items=[Selection(sku_id=r.id, version=r.version) for r in rows], include_cost=body.include_cost), source_db=db)
    book = load_workbook(BytesIO(original))
    numeric = {'Цена': '# ##0.00 "₽"', 'Себестоимость': '# ##0.00 "₽"', 'Остаток': '0', 'Количество': '0'}
    for sheet in book:
        headers = [c.value for c in sheet[1]]
        for row in sheet.iter_rows(min_row=2):
            for cell, header in zip(row, headers):
                if header in numeric and cell.value not in (None, ''):
                    cell.value = float(cell.value)
                    cell.number_format = numeric[header]
        sheet.freeze_panes = 'A2'
    selected_ids = [r.id for r in rows]
    sheet = book['Товары']
    sheet.cell(1, sheet.max_column+1, 'Площадки')
    channel_column = sheet.max_column
    for index, sku in enumerate(rows, 2):
        sheet.cell(index, channel_column, ', '.join(sku.channels)).data_type = 's'
    from ..marketplace_work_models import MarketplaceAccount as Account
    offers = book.create_sheet('Предложения площадок')
    offers.append(['ID товара', 'Площадка', 'Внешний артикул', 'Код продавца', 'Название', 'Штрихкоды', 'Упаковка', 'Единиц товара', 'Версия'])
    for offer, provider in db.execute(select(Offer, Account.provider).join(Account, (Offer.account_id == Account.id) & (Offer.tenant_id == Account.tenant_id)).where(Offer.tenant_id == user['tenant_id'], Offer.sku_id.in_(selected_ids)).order_by(Offer.id).limit(5001)):
        offers.append([offer.sku_id, provider, offer.external_sku, offer.article, offer.name, '; '.join(offer.barcodes), offer.packaging, offer.unit_factor, offer.version])
        for cell in offers[offers.max_row]:
            if isinstance(cell.value, str): cell.data_type = 's'
    from ..core_field_provenance_models import CoreFieldProvenance
    origins = book.create_sheet('Происхождение')
    origins.append(['ID товара', 'Поле', 'Источник', 'Основание', 'Дата', 'Версия SKU'])
    for binding in db.scalars(select(CoreFieldProvenance).where(CoreFieldProvenance.tenant_id == user['tenant_id'], CoreFieldProvenance.sku_id.in_(selected_ids)).order_by(CoreFieldProvenance.sku_id, CoreFieldProvenance.field_key).limit(5001)):
        origins.append([binding.sku_id, core_field_provenance.KEYS.get(binding.field_key, (binding.field_key,))[0], binding.source_system, binding.source_ref, binding.effective_on, binding.sku_version])
        for cell in origins[origins.max_row]:
            if isinstance(cell.value, str): cell.data_type = 's'
            if cell.column == 5: cell.number_format = 'DD.MM.YYYY'
    # Enrich with the operational fields and documents which the old writer
    # intentionally keeps outside its product/food projection.
    attrs = book.create_sheet('Операционные атрибуты')
    attrs.append(['ID товара', 'Поле', 'Значение', 'Источник', 'Основание', 'Дата'])
    from ..sku_attribute_models import SKUAttribute
    for row in db.scalars(select(SKUAttribute).where(SKUAttribute.tenant_id == user['tenant_id'], SKUAttribute.sku_id.in_([r.id for r in rows])).order_by(SKUAttribute.sku_id, SKUAttribute.key).limit(5001)):
        values = [row.sku_id, sku_attributes.KEYS.get(row.key, {}).get('label', row.key), row.value, row.source_kind, row.source_ref, row.effective_on]
        attrs.append(values)
        for cell in attrs[attrs.max_row]:
            if isinstance(cell.value, str): cell.data_type = 's'
            if cell.column == 6: cell.number_format = 'DD.MM.YYYY'
    docs = book.create_sheet('Документы')
    docs.append(['ID товара', 'Тип', 'Номер', 'Выдан', 'Действует до', 'Файл'])
    for r in db.scalars(select(QualityDocument).where(QualityDocument.tenant_id == user['tenant_id'], QualityDocument.sku_id.in_([r.id for r in rows])).order_by(QualityDocument.sku_id, QualityDocument.id).limit(5001)):
        docs.append([r.sku_id, r.kind, r.number, r.valid_from, r.valid_until, r.file_ref])
        for cell in docs[docs.max_row]:
            if isinstance(cell.value, str): cell.data_type = 's'
            if cell.column in (4, 5): cell.number_format = 'DD.MM.YYYY'
    if sum(sheet.max_row-1 for sheet in book) > 5000:
        raise HTTPException(422, 'Общий предел источников — 5000 строк; сократите выбор')
    conditions = book.create_sheet('Условия выгрузки')
    for row in [('Параметр', 'Значение'), ('Период', 'Текущее состояние каталога'), ('Фильтр', 'Выбранные товары' if body.ids else 'Все товары'),
                ('Количество', len(rows)), ('Время, UTC', now().astimezone(timezone.utc).replace(tzinfo=None)), ('Автор', user['id']), ('Снимок источников', source['source_hash'])]:
        conditions.append(row)
        for cell in conditions[conditions.max_row]:
            if isinstance(cell.value, str): cell.data_type = 's'
    conditions['B5'].number_format = 'DD.MM.YYYY HH:MM'
    stream = BytesIO()
    book.save(stream)
    if stream.tell() > MAX_BYTES: raise HTTPException(422, 'Выгрузка превышает 5 МиБ; сократите выбор')
    return {'filename': 'slimteam-catalog-extended.xlsx', 'content_base64': base64.b64encode(stream.getvalue()).decode()}
