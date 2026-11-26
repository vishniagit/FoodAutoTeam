"""Compare and apply the owner workbook entirely against local catalog identities."""
import json
import re
from collections import Counter, defaultdict
from datetime import timedelta

from fastapi import HTTPException
from sqlalchemy import delete, select, union
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import load_only

from ..catalog_matrix_models import CatalogMatrixBatch, CatalogMatrixPreview
from ..domains import workspace_v2
from ..domains.catalog import ProductFields
from ..domains.platform_v3.catalog_schemas import BatchMapping
from ..marketplace_work_models import MarketplaceAccount, MarketplaceFact, MarketplaceOffer
from ..models import Audit, SKU, now
from ..report_models import FactSKUDay
from ..security import permissions
from ..warehouse_stock_models import FulfillmentDecision
from ..workspace_models import BundleComponent
from ..workspace_v2_models import WorkspaceProductDetail
from . import calc_settings, catalog_codes, facts_v3, fulfillment, platform_catalog, sku_lifecycle
from .audit import log
from .calculation_center import product, whole_workspace
from .catalog_code_reservation import lock_codes, writer_lease
from .catalog_matrix_workbook import header, parse, workbook_format, write_book
from .sku_matrix import digest

PROVIDERS = ('wb', 'ozon', 'ym')
PAGE_SIZE = 50
FF_LINK = '/supply?tab=fulfillment'
JOURNAL = '/settings?tab=audit'
BUNDLE = 'комплектация'
COMPONENT = 'единица'


def normalized_name(value):
    return re.sub(r'[^\w]+', '', value.casefold().replace('ё', 'е').replace('×', 'х').replace('x', 'х'))


def sku_fields(sku):
    return (sku.id, sku.version, sku.code) if sku else None


def id_snapshot(offer):
    return (offer['id'], offer['version'], offer['sku_id'])


class Catalog:
    def __init__(self, db, tenant):
        records = list(db.scalars(select(SKU).options(load_only(
            SKU.id, SKU.code, SKU.name, SKU.ean, SKU.status, SKU.version, SKU.is_component,
            SKU.status_reason, SKU.status_note, SKU.resume_on,
        )).where(SKU.tenant_id == tenant, SKU.code.not_in(('shared', '__shared__'))).order_by(SKU.code)))
        self.skus = {sku.id: sku for sku in records}
        self.current, self.previous = catalog_codes.resolver(db, tenant, records)
        self.eans = {sku.ean: sku for sku in records if sku.ean}
        self.names = defaultdict(list)
        self.aliases = defaultdict(list)
        for sku in records:
            self.names[normalized_name(sku.name)].append(sku)
        for code, sku in sorted(self.previous.items()):
            self.aliases[sku.id].append(code)
        self.offers = {}
        self.by_sku = defaultdict(list)
        self.external = defaultdict(list)
        self.articles = defaultdict(list)
        query = select(MarketplaceOffer, MarketplaceAccount.provider).join(MarketplaceAccount,
            (MarketplaceAccount.id == MarketplaceOffer.account_id) &
            (MarketplaceAccount.tenant_id == MarketplaceOffer.tenant_id)).where(
                MarketplaceOffer.tenant_id == tenant, MarketplaceAccount.provider.in_(PROVIDERS)).order_by(
                    MarketplaceAccount.provider, MarketplaceOffer.external_sku, MarketplaceOffer.id)
        for offer, provider in db.execute(query):
            row = {k: getattr(offer, k) for k in ('id', 'sku_id', 'external_sku', 'product_id',
                'article', 'name', 'barcodes', 'version', 'unit_factor', 'packaging')}
            row['provider'] = provider
            self.offers[offer.id] = row
            self.by_sku[offer.sku_id].append(row)
            self.external[provider, offer.external_sku].append(row)
            if offer.article:
                self.articles[provider, catalog_codes.lookup_key(offer.article)].append(row)
        self.components = defaultdict(dict)
        for entry in db.scalars(select(BundleComponent).where(BundleComponent.tenant_id == tenant)):
            if entry.bundle_id in self.skus and entry.component_id in self.skus:
                self.components[entry.bundle_id][entry.component_id] = entry.quantity
        self.bundle_flags = set(db.scalars(select(WorkspaceProductDetail.sku_id).where(
            WorkspaceProductDetail.tenant_id == tenant, WorkspaceProductDetail.is_bundle)))
        self.ff_blocked = {decision.proposal.get('sku_id') for decision in db.scalars(
            select(FulfillmentDecision).where(FulfillmentDecision.tenant_id == tenant, FulfillmentDecision.kind == 'kit'))}

    def kind(self, sku):
        if sku.id in self.bundle_flags or self.components.get(sku.id):
            return 'bundle'
        return 'component' if sku.is_component else 'product'

    def cards(self, row):
        for provider in ('wb', 'ozon'):
            sku, article = row[provider + '_sku'], row[provider + '_article']
            if sku:
                matches = self.external.get((provider, sku), [])
                if len(matches) > 1 and article:
                    matches = [offer for offer in matches if catalog_codes.lookup_key(offer['article']) == catalog_codes.lookup_key(article)] or matches
                yield provider, sku, matches, True
            elif article:
                yield provider, article, self.articles.get((provider, catalog_codes.lookup_key(article)), []), False


def summary(offer):
    return ' · '.join(value for value in (offer['provider'].upper(), offer['external_sku'], offer['article']) if value)


def issue(kind, row=None, *, sku=None, offer=None, message, can_apply=False, default=False, href=None, **context):
    if offer:
        context['offer_version'] = offer['version']
    token = digest([kind, row, sku_fields(sku), id_snapshot(offer) if offer else None, context])
    error = context.get('error')
    return {'id': token, 'kind': kind, 'row': error['row'] if error else row['row'] if row else None,
            'code': error['code'] if error else row['code'] if row else sku.code if sku else None,
            'sku_id': sku.id if sku else None, 'offer_id': offer['id'] if offer else None,
            'provider': offer['provider'] if offer else context.get('provider'),
            'message': message, 'can_apply': can_apply, 'default_selected': default and can_apply, 'href': href,
            'status_change': context.get('status_change'),
            'decision_actions': decision_actions(kind, offer),
            '_context': context}


def decision_actions(kind, offer):
    if kind == 'matrix_error' or (kind == 'needs_decision' and offer is None):
        return ['keep']
    if offer and kind in ('needs_decision', 'not_in_matrix'):
        return ['keep', 'link', 'unlink'] if offer['sku_id'] else ['keep', 'link']
    return []


def reviewed_issues(db, tenant, result):
    decisions = db.scalars(select(Audit.detail).where(Audit.tenant_id == tenant,
        Audit.action == 'catalog.matrix_decision', Audit.detail['sha256'].as_string() == result['sha256']))
    reviewed = {tuple(detail['decision_state']) for detail in decisions}
    result['items'] = [item for item in result['items'] if decision_state(item) not in reviewed]
    return result


def decision_state(item):
    return (item['kind'], item['offer_id'] or item['id'], item['_context'].get('offer_version'))


def workbook_config(db, tenant):
    return json.loads(calc_settings.get(db, tenant, 'catalog.matrix_workbook'))


def compare_in_db(db, tenant, catalog, parsed):
    today = sku_lifecycle.today()
    days = calc_settings.get(db, tenant, 'catalog.matrix_sales_days')
    window = (today - timedelta(days=days-1), today)
    materialized = select(FactSKUDay.sku_id).where(
        FactSKUDay.tenant_id == tenant, FactSKUDay.sku_id.is_not(None),
        FactSKUDay.day.between(*window), FactSKUDay.units > 0,
    )
    sales_facts = select(MarketplaceOffer.sku_id).join(MarketplaceFact,
        (MarketplaceFact.tenant_id == MarketplaceOffer.tenant_id) &
        (MarketplaceFact.account_id == MarketplaceOffer.account_id) &
        (MarketplaceFact.external_sku == MarketplaceOffer.external_sku),
    ).where(MarketplaceOffer.tenant_id == tenant, MarketplaceOffer.sku_id.is_not(None),
            MarketplaceFact.kind == 'sales', MarketplaceFact.category == 'sale',
            MarketplaceFact.day.between(*window), MarketplaceFact.quantity > 0)
    recent_sales = set(db.scalars(union(materialized, sales_facts)))
    return reviewed_issues(db, tenant, compare(catalog, parsed, recent_sales))


def diff(db, user, parsed):
    whole_workspace(user)
    return compare_in_db(db, user['tenant_id'], Catalog(db, user['tenant_id']), parsed)


def compare(catalog, parsed, recent_sales):
    settings = workbook_format(parsed.get('config'))
    rows = parsed['rows']
    recipes = parsed['recipes']
    by_code = {row['code']: row for row in rows if row['code']}
    by_id = {}
    targets = {}
    resolved_cards = {}
    mentioned_offers = set()
    issues = []
    invalid_rows = {e['row'] for e in parsed['errors'] if e['sheet'] == 'matrix'}
    invalid_recipes = {e['code'] for e in parsed['errors'] if e['sheet'] == 'recipe'}
    invalid_recipe_statuses = {e['code'] for e in parsed['errors']
                               if e['sheet'] == 'recipe' and e.get('field') == 'status'}
    working_bundles = defaultdict(list)
    for bundle_id, components in catalog.components.items():
        if not sku_lifecycle.is_off(catalog.skus[bundle_id].status):
            for component_id in components:
                working_bundles[component_id].append(catalog.skus[bundle_id].code)
    for error in parsed['errors']:
        issues.append(issue('matrix_error', by_code.get(error['code']), message=error['message'], error=error))

    for row in rows:
        sku_id, code, number = row['sku_id'], row['code'], row['row']
        cards = list(catalog.cards(row))
        resolved_cards[number] = cards
        mentioned_offers.update(offer['id'] for _, _, matches, _ in cards for offer in matches)
        exact_targets = {offer['sku_id'] for _, _, matches, exact in cards if exact and len(matches) == 1
                         for offer in matches if offer['sku_id'] in catalog.skus}
        card_targets = {offer['sku_id'] for _, _, matches, _ in cards if len(matches) == 1
                        for offer in matches if offer['sku_id'] in catalog.skus}
        by_internal_id = catalog.skus.get(sku_id)
        by_current_code = catalog.current.get(code)
        by_previous_code = catalog.previous.get(code)
        barcode = catalog.eans.get(row['ean'])
        sku = by_internal_id or by_current_code or by_previous_code
        evidence = 'id' if by_internal_id else 'code' if by_current_code else 'alias' if by_previous_code else None
        if not sku and len(card_targets) == 1:
            sku = catalog.skus[next(iter(card_targets))]
            evidence = 'offer_sku' if sku.id in exact_targets else 'offer_article'
        if not sku and not card_targets and barcode:
            sku, evidence = barcode, 'barcode'
        if (not sku_id and by_current_code and by_current_code.status == 'archived' and len(exact_targets) == 1
                and (active := catalog.skus[next(iter(exact_targets))]).status != 'archived'):
            sku, evidence = active, 'offer_sku'
        if sku_id and not by_internal_id:
            invalid_rows.add(number)
            issues.append(issue('matrix_error', row, message='Внутренний ID отсутствует в каталоге'))
        if not sku and len(card_targets) > 1:
            invalid_rows.add(number)
            issues.append(issue('needs_decision', row, message='Карточки строки ведут к разным товарам'))
        if sku:
            by_id.setdefault(sku.id, []).append(row)
        targets[number] = (sku, evidence)
    for same_sku in by_id.values():
        if len(same_sku) > 1:
            for row in same_sku:
                invalid_rows.add(row['row'])
                issues.append(issue('matrix_error', row, message='Несколько строк указывают на один внутренний ID',
                                    sku=targets[row['row']][0]))
    # Include invalid rows in coverage so an error does not masquerade as a missing SKU.
    by_name, by_barcode = defaultdict(list), defaultdict(list)
    for row in rows:
        if row['ean']:
            by_barcode[row['ean']].append(row)
        if row['name']:
            by_name[normalized_name(row['name'])].append(row)

    for row in rows:
        code, number, ean = row['code'], row['row'], row['ean']
        sku, evidence = targets[number]
        if row['ff_code']:
            issues.append(issue('ff_code', row, sku=sku, message=f"КОД ФФ в файле: {row['ff_code']}"))
        if number in invalid_rows:
            continue
        start = len(issues)
        if not sku or (ean and ean != sku.ean):
            try:
                ProductFields.validate_ean(ean or None)
            except ValueError as error:
                invalid_rows.add(number)
                issues.append(issue('matrix_error', row, sku=sku, message=str(error)))
                continue
            owner = catalog.eans.get(ean)
            if owner and (not sku or owner.id != sku.id):
                invalid_rows.add(number)
                issues.append(issue('matrix_error', row, sku=sku, message=f'Штрихкод уже у товара {owner.code}'))
                continue
        if not sku or (row['name'] and row['name'] != sku.name):
            if len(row['name']) not in range(3, 201):
                invalid_rows.add(number)
                issues.append(issue('matrix_error', row, sku=sku, message='Название должно содержать от 3 до 200 символов'))
                continue

        if not sku:
            issues.append(issue('missing_sku', row, message='Создать компонент' if row['kind'].casefold() == COMPONENT else 'Создать товар',
                                can_apply=True))
        elif catalog_codes.lookup_key(sku.code) != code and evidence != 'alias':
            owner = catalog.current.get(code)
            alias_owner = catalog.previous.get(code)
            available = not alias_owner or alias_owner.id == sku.id
            dependency = owner and owner.id != sku.id
            if dependency:
                destination_rows = by_id.get(owner.id, [])
                owner_is_moving = (len(destination_rows) == 1 and destination_rows[0]['row'] not in invalid_rows
                                   and destination_rows[0]['code'] != code)
                if not owner_is_moving and owner.status == 'archived' and owner.id not in by_id:
                    duplicate_code = next_duplicate_code(catalog, by_code, code)
                    issues.append(issue('code_differs', row, sku=owner, message=f'Переименовать архивный дубль {code} → {duplicate_code}',
                                        can_apply=True, code=duplicate_code, archive_move=True))
                    owner_is_moving = True
                available = available and owner_is_moving
            issues.append(issue('code_differs', row, sku=sku, message=f'Сменить код {sku.code} → {code}'
                                + (f' · сначала освободите резерв товара {alias_owner.code}' if alias_owner and alias_owner.id != sku.id else '')
                                + (f' · занят товаром {owner.name}' if dependency else ''),
                                can_apply=available, default=evidence == 'offer_sku' and not dependency, code=code))
        if sku and ((row['name'] and sku.name != row['name']) or (ean and sku.ean != ean)):
            changes = []
            if row['name'] and row['name'] != sku.name:
                changes.append(f'Название «{sku.name}» → «{row["name"]}»')
            if ean and ean != sku.ean:
                changes.append(f'ШК {sku.ean or "—"} → {ean}')
            issues.append(issue('data_differs', row, sku=sku, message=' · '.join(changes),
                                can_apply=True, name=row['name'], ean=ean))
        for provider, reference, matches, exact in resolved_cards[number]:
            if len(matches) != 1:
                issues.append(issue('needs_decision', row, sku=sku, provider=provider, reference=reference,
                                    message=f'{provider.upper()} {reference} · ' + ('найдено несколько карточек' if matches else 'карточка отсутствует в каталоге')))
            else:
                offer = matches[0]
                if not sku or offer['sku_id'] != sku.id:
                    linked = catalog.skus.get(offer['sku_id'])
                    issues.append(link_issue(row, sku, offer, exact, linked, require_create=not sku))
        recipe = recipes.get(code)
        issues.extend(status_issues(row, sku, recipe if code not in invalid_recipe_statuses else None,
                                    recent_sales, working_bundles, settings))
        composition_issues(catalog, row, sku, recipe, by_code, targets, invalid_rows, invalid_recipes, issues, check_name=not parsed['explicit_offers'])
        if len(issues) == start:
            issues.append(issue('ok', row, sku=sku, message='Соответствует каталогу'))

    if parsed['explicit_offers']:
        explicit_matches(catalog, parsed['offers'], by_id, invalid_rows, mentioned_offers, issues)
    else:
        ym_matches(catalog, by_code, by_barcode, by_name, targets, invalid_rows, mentioned_offers, issues)
    for sku in catalog.skus.values():
        if sku.id not in by_id:
            issues.append(issue('not_in_matrix', sku=sku, message=f'Товар отсутствует в матрице · {sku.name}'))
    for offer in catalog.offers.values():
        if offer['id'] not in mentioned_offers:
            issues.append(issue('not_in_matrix', sku=catalog.skus.get(offer['sku_id']), offer=offer,
                                message=f'Карточка отсутствует в матрице · {summary(offer)}'))
    # Rows can acquire errors later (for example, a missing component). Keep their issues
    # for review and discard all proposed mutations for those rows during apply.
    for entry in issues:
        if entry['row'] in invalid_rows:
            entry['can_apply'] = entry['default_selected'] = False
        elif entry['can_apply'] and entry['kind'] in settings['selected_groups']:
            entry['default_selected'] = True
    return {'sha256': parsed['sha256'], 'items': issues, 'header_matches': parsed.get('header_matches', [])}


def status_issues(row, sku, recipe, recent_sales, working_bundles, settings):
    main_value, recipe_value = row.get('status', ''), (recipe or {}).get('status', '')
    status_values = settings['status_values']
    main = status_values['main'].get(header(main_value))
    fallback = status_values['recipes'].get(header(recipe_value))
    if main_value and recipe_value and main and fallback and main != fallback:
        yield issue('warning', row, sku=sku, message=(
            f'Статусы листов расходятся: «{main_value}» в матрице и «{recipe_value}» '
            f'в строке {recipe["row"]} листа «{settings["names"]["recipes"]}». Используется основной лист.'
        ))
    value, target = (main_value, main) if main_value else (recipe_value, fallback)
    if value and not target:
        yield issue('warning', row, sku=sku, message=f'Неизвестный статус «{value}». Статус товара не изменится.')
    if target in (None, 'draft') or not sku or sku.status in ('draft', target):
        return
    if target == 'archived':
        message, reason, note = 'В архив', 'discontinued', None
    elif target == 'paused' and sku.status == 'active':
        message, reason, note = 'На паузу', 'other', f'Статус в матрице: {value}'[:500]
    elif target == 'active' and sku.status in sku_lifecycle.OFF:
        message = ('Вернуть в работу' if sku.status == 'paused' else
                   'Вернуть из архива · товар станет черновиком до согласования')
        reason = note = None
    else:
        return
    yield issue('status_differs', row, sku=sku, message=f'{message} · {sku.name}', can_apply=True,
                status_change={
                    'matrix_status': value, 'current_status': sku.status,
                    'current_label': sku_lifecycle.LABELS.get(sku.status, sku.status),
                    'current_reason': sku_lifecycle.reason_label(sku) or sku.status_reason,
                    'current_note': sku.status_note, 'target_status': target, 'reason': reason, 'note': note,
                    'recent_sales': sku.id in recent_sales, 'working_bundles': sorted(working_bundles[sku.id]),
                })


def next_duplicate_code(catalog, file_codes, code):
    for index in range(1, 5001):
        suffix = '-DUP' if index == 1 else f'-DUP-{index}'
        candidate = code[:64 - len(suffix)] + suffix
        if not (candidate in catalog.current or candidate in catalog.previous or candidate in file_codes):
            return candidate
    raise HTTPException(422, 'Не удалось предложить код архивному дублю')


def link_issue(row, sku, offer, exact, previous, *, require_create=False):
    return issue('card_link', row, sku=sku, offer=offer, message=(
        f'{"Перепривязать" if offer["sku_id"] else "Привязать"} {summary(offer)}'
        + (f' · сейчас {previous.code}' if previous else '')),
        can_apply=not sku or sku.status != 'archived', default=exact and not require_create,
        previous=sku_fields(previous), require_create=require_create)


def composition_issues(catalog, row, sku, recipe, by_code, targets, invalid_rows, invalid_recipes, issues, *, check_name):
    if not recipe or not recipe['components']:
        if row['kind'].casefold() == BUNDLE:
            invalid_rows.add(row['row'])
            issues.append(issue('matrix_error', row, sku=sku, message='У набора отсутствует состав'))
        return
    if row['code'] in invalid_recipes:
        invalid_rows.add(row['row'])
        return
    desired, identified = Counter(), Counter()
    for code, quantity in recipe['components'].items():
        component_row = by_code.get(code)
        if component_row and component_row['row'] not in invalid_rows:
            component = targets[component_row['row']][0]
            if not component:
                desired[code, None] += quantity
                continue
        else:
            component = catalog.current.get(code) or catalog.previous.get(code)
        if not component:
            invalid_rows.add(row['row'])
            issues.append(issue('matrix_error', row, sku=sku, message=f'Компонент {code} отсутствует в матрице и каталоге'))
            continue
        desired[code, component.id] += quantity
        identified[component.id] += quantity
    if row['row'] in invalid_rows:
        return
    total = sum(recipe['components'].values())
    count = re.search(r'[хx×]\s*(\d{1,7})\s*шт\b', row['name'], re.I)
    if check_name and count and int(count[1]) != total:
        issues.append(issue('warning', row, sku=sku, message=f'В названии {count[1]} шт., в составе {total} шт.'))
    if sku and identified == catalog.components.get(sku.id, {}) and len(identified) and total == sum(identified.values()):
        return
    blocked = sku and sku.id in catalog.ff_blocked
    supported = len(identified) + sum(1 for _, sid in desired if sid is None) <= 100 and max(recipe['components'].values()) <= 10000
    components = sorted((code, identity, amount) for (code, identity), amount in desired.items())
    current = catalog.components.get(sku.id, {}) if sku else {}
    before = ', '.join(f'{catalog.skus[identity].code} × {amount}' for identity, amount in current.items()) or '—'
    after = ', '.join(f'{code} × {amount}' for code, _, amount in components)
    label = ('Состав отличается · измените на экране подтверждения фулфилмента' if blocked
             else 'Задать состав набора' if supported else 'Состав превышает предел редактора')
    issues.append(issue('composition_differs', row, sku=sku, message=f'{label} · {before} → {after}',
        can_apply=not blocked and supported, href=FF_LINK if blocked else None,
        components=components, current=sorted(current.items())))


def explicit_matches(catalog, exported, by_id, invalid, mentioned, issues):
    seen = Counter(row['id'] for row in exported)
    for row in exported:
        offer = catalog.offers.get(row['id'])
        if not offer or offer['provider'] != row['provider'] or offer['external_sku'] != row['external_sku'] or seen[row['id']] != 1:
            issues.append(issue('matrix_error', message='Карточка из листа «Карточки SlimTeam» отсутствует или повторяется', entry=row))
            continue
        mentioned.add(offer['id'])
        if row['sku_id'] and offer['sku_id'] != row['sku_id']:
            matches = by_id.get(row['sku_id'], [])
            if len(matches) == 1 and matches[0]['row'] not in invalid:
                sku = catalog.skus[row['sku_id']]
                # The ordinary columns already cover the first WB/Ozon card.
                if not any(item['kind'] == 'card_link' and item['offer_id'] == offer['id'] for item in issues):
                    issues.append(link_issue(matches[0], sku, offer, True, catalog.skus.get(offer['sku_id'])))
        elif not row['sku_id'] and offer['sku_id']:
            issues.append(issue('needs_decision', offer=offer, sku=catalog.skus.get(offer['sku_id']),
                                message=f'В выгрузке карточка не привязана · {summary(offer)}'))


def ym_matches(catalog, codes, barcodes, names, targets, invalid, mentioned, issues):
    for offer in catalog.offers.values():
        if offer['provider'] != 'ym':
            continue
        seller = codes.get(catalog_codes.lookup_key(offer['article']))
        if seller is None:
            alias = catalog.previous.get(catalog_codes.lookup_key(offer['article']))
            if alias:
                seller = next((row for row in codes.values() if targets[row['row']][0] is alias), None)
        barcode_rows = {row['row']: row for barcode in offer['barcodes'] for row in barcodes.get(str(barcode), [])}
        name_rows = names.get(normalized_name(offer['name']), [])
        sku_by_barcode = {catalog.eans[str(barcode)].id for barcode in offer['barcodes'] if str(barcode) in catalog.eans}
        sku_by_name = {sku.id for sku in catalog.names.get(normalized_name(offer['name']), [])}
        row = next(iter(barcode_rows.values()), None) if len(barcode_rows) == 1 else seller
        if not row and not barcode_rows:
            continue
        if row is None:
            row = next(iter(barcode_rows.values()))
        mentioned.add(offer['id'])
        sku = targets[row['row']][0]
        conflicting_rows = (seller and seller is not row) or len(barcode_rows) > 1 or (len(name_rows) == 1 and name_rows[0] is not row)
        if (conflicting_rows or (sku and (sku_by_barcode - {sku.id} or (len(sku_by_name) == 1 and sku.id not in sku_by_name)))):
            issues.append(issue('needs_decision', row, sku=sku, offer=offer,
                                message=f'Яндекс Маркет {offer["article"]} · артикул, штрихкод или название указывают на разные товары'))
        elif row['row'] not in invalid and (not sku or offer['sku_id'] != sku.id):
            issues.append(link_issue(row, sku, offer, False, catalog.skus.get(offer['sku_id']), require_create=not sku))


def preview(db, user, parsed):
    if 'catalog.write' not in permissions(user):
        return diff(db, user, parsed)
    writer_lease(db)
    facts_v3.lock(db, user['tenant_id'])
    result = diff(db, user, parsed)
    tenant, actor, sha = user['tenant_id'], user['id'], parsed['sha256']
    instant = now()
    db.execute(delete(CatalogMatrixPreview).where(CatalogMatrixPreview.tenant_id == tenant,
        CatalogMatrixPreview.expires_at < instant))
    record = db.get(CatalogMatrixPreview, (tenant, actor, sha))
    if record is None:
        record = CatalogMatrixPreview(tenant_id=tenant, actor=actor, sha256=sha)
        db.add(record)
    record.parsed = parsed
    record.expires_at = instant + timedelta(hours=2)
    db.commit()
    return result


def apply(db, user, sha256, selections, idempotency_key):
    whole_workspace(user)
    tenant, actor = user['tenant_id'], user['id']
    if len(set(selections)) != len(selections):
        raise HTTPException(422, 'Пункт повторяется')
    request_hash = digest([sha256, sorted(selections)])
    try:
        writer_lease(db)
        facts_v3.lock(db, tenant)
        previous = db.get(CatalogMatrixBatch, (tenant, actor, idempotency_key))
        if previous:
            if previous.request_hash != request_hash:
                raise HTTPException(409, 'Этот ключ уже использован для другого набора изменений')
            return previous.result
        parsed = stored_file(db, tenant, actor, sha256)
        catalog = Catalog(db, tenant)
        available = {item['id']: item for item in compare_in_db(db, tenant, catalog, parsed)['items'] if item['can_apply']}
        if any(identity not in available for identity in selections):
            raise HTTPException(409, 'Выбранные расхождения изменились. Обновите предпросмотр')
        items = sorted((available[identity] for identity in selections), key=lambda item: (item['row'], item['id']))
        result = apply_items(db, user, parsed, items, catalog)
        db.add(CatalogMatrixBatch(tenant_id=tenant, actor=actor, idempotency_key=idempotency_key,
                                 request_hash=request_hash, result=result))
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Каталог изменился. Обновите предпросмотр') from None
    except OperationalError as error:
        db.rollback()
        if getattr(error.orig, 'sqlstate', None) in ('40001', '40P01', '55P03'):
            raise HTTPException(409, 'Каталог меняется в другой операции. Обновите предпросмотр') from None
        raise
    except Exception:
        db.rollback()
        raise


def stored_file(db, tenant, actor, sha256):
    record = db.scalar(select(CatalogMatrixPreview).where(
        CatalogMatrixPreview.tenant_id == tenant, CatalogMatrixPreview.actor == actor,
        CatalogMatrixPreview.sha256 == sha256, CatalogMatrixPreview.expires_at > now()))
    if record is None:
        raise HTTPException(409, 'Предпросмотр устарел. Загрузите файл ещё раз')
    if record.parsed.get('config', {}) != workbook_config(db, tenant):
        raise HTTPException(409, 'Словари матрицы изменились. Загрузите файл ещё раз')
    return record.parsed


def decide(db, user, body):
    whole_workspace(user)
    tenant = user['tenant_id']
    writer_lease(db)
    facts_v3.lock(db, tenant)
    parsed = stored_file(db, tenant, user['id'], body.sha256)
    catalog = Catalog(db, tenant)
    result = compare_in_db(db, tenant, catalog, parsed)
    item = next((item for item in result['items'] if item['id'] == body.issue_id), None)
    if not item or body.action not in item['decision_actions']:
        raise HTTPException(409, 'Решение уже принято или карточка изменилась. Загрузите файл ещё раз')
    context = {'source': 'catalog_matrix', 'sha256': body.sha256, 'row': item['row']}
    state = list(decision_state(item))
    offer_id = item['offer_id']
    if body.action == 'link':
        sku = product(db, user, body.sku_id)
        offer = catalog.offers[offer_id]
        packaging = 'bundle' if catalog.kind(sku) == 'bundle' else body.packaging
        mapping = dict(offer_id=offer_id, version=offer['version'], sku_id=sku.id, sku_version=body.sku_version,
                       packaging=packaging, unit_factor=1 if packaging == 'bundle' else body.unit_factor)
        mapped = platform_catalog.map_batch(db, user, BatchMapping(items=[mapping]), commit=False,
                                            audit_contexts={offer_id: context})
        state[2] = mapped['items'][0]['version']
    elif body.action == 'unlink':
        unlink = platform_catalog.unlink(db, user, offer_id, catalog.offers[offer_id]['version'], commit=False, audit_context=context)
        platform_catalog.refresh_mapping_facts(db, user, [offer_id])
        state[2] = unlink['version']
    log(db, user, 'catalog.matrix_decision', {**context, 'decision_state': state, 'action': body.action,
        'sku_id': body.sku_id, 'reason': body.reason, 'message': item['message']})
    db.flush()
    result = diff(db, user, parsed)
    catalog_codes.commit(db)
    return result


def apply_items(db, user, parsed, items, catalog):
    groups = defaultdict(list)
    for item in items:
        groups[item['kind']].append(item)
    rows = {row['row']: row for row in parsed['rows']}
    tenant, sha = user['tenant_id'], parsed['sha256']
    ids_by_row = {item['row']: item['sku_id'] for item in items if item['sku_id'] and not item['_context'].get('archive_move')}
    created = {}

    def context(item):
        return {'source': 'catalog_matrix', 'sha256': sha, 'row': item['row']}

    def target(item):
        identity = ids_by_row.get(item['row'])
        if not identity:
            raise HTTPException(422, f'Строка {item["row"]}: выберите также создание товара')
        return product(db, user, identity)

    # Other catalog status commands also lock SKU rows. Compare fresh versions
    # before applying any selected matrix changes to those products.
    versions = {item['sku_id']: catalog.skus[item['sku_id']].version for item in groups['status_differs']}
    if versions and dict(db.execute(select(SKU.id, SKU.version).where(
        SKU.tenant_id == tenant, SKU.id.in_(versions)).order_by(SKU.id).with_for_update()).all()) != versions:
        raise HTTPException(409, 'Статус товара изменился. Обновите предпросмотр')

    code_changes = [(item['sku_id'], catalog.skus[item['sku_id']].version, item['_context']['code'],
                     'Сверка с матрицей', context(item)) for item in groups['code_differs']]
    new_codes = {rows[item['row']]['code'] for item in groups['missing_sku']}
    all_codes = new_codes | {catalog_codes.lookup_key(catalog.skus[sid].code) for sid, *_ in code_changes} | {
        code for _, _, code, _, _ in code_changes}
    if all_codes:
        lock_codes(db, tenant, sorted(all_codes))
    for item in groups['missing_sku']:
        row = rows[item['row']]
        created[row['code']] = fulfillment.create_product(db, user, row['code'], row['name'],
            row['kind'].casefold() == COMPONENT, ean=row['ean'] or None, audit_context=context(item))
        ids_by_row[item['row']] = created[row['code']].id
    catalog_codes.change_many(db, user, code_changes)

    mappings, mapping_contexts = [], {}
    for item in groups['card_link']:
        row, sku, offer = rows[item['row']], target(item), catalog.offers[item['offer_id']]
        packaging = 'bundle' if row['kind'].casefold() == BUNDLE else offer['packaging']
        if packaging not in ('product', 'pack', 'multipack', 'bundle'):
            packaging = 'product'
        factor = 1 if packaging == 'bundle' else offer['unit_factor'] or 1
        mappings.append(dict(offer_id=offer['id'], version=offer['version'], sku_id=sku.id, sku_version=sku.version,
                             packaging=packaging, unit_factor=factor))
        mapping_contexts[offer['id']] = context(item)
    for offset in range(0, len(mappings), 100):
        platform_catalog.map_batch(db, user, BatchMapping(items=mappings[offset:offset + 100]),
                                   commit=False, audit_contexts=mapping_contexts)
    for item in groups['composition_differs']:
        sku = target(item)
        counts = Counter()
        for code, identity, quantity in item['_context']['components']:
            if identity is None and code not in created:
                raise HTTPException(422, f'Выберите также создание компонента {code}')
            counts[identity or created[code].id] += quantity
        if max(counts.values(), default=0) > 10000:
            raise HTTPException(422, 'Количество одного компонента превышает 10 000')
        workspace_v2.update_product_bundle(sku.id, workspace_v2.BundleEdit(version=sku.version,
            components=[dict(component_id=identity, quantity=quantity) for identity, quantity in counts.items()]),
            user, db, commit=False, audit_context=context(item))
    for item in groups['data_differs']:
        sku, row = target(item), rows[item['row']]
        body = workspace_v2.ProductEdit.model_construct(version=sku.version, name=row['name'] or sku.name,
            **({'ean': row['ean']} if row['ean'] and row['ean'] != sku.ean else {}))
        workspace_v2.update_product_data(sku.id, body, user, db, commit=False, matrix_edit=True, audit_context=context(item))

    for item in groups['status_differs']:
        change = item['_context']['status_change']
        sku = catalog.skus[item['sku_id']]
        sku_lifecycle.change(db, user, [sku.id], change['target_status'], change['reason'], change['note'],
                             audit_context={**context(item), 'matrix_status': change['matrix_status'],
                                            'name': sku.name,
                                            'previous_reason': sku.status_reason, 'previous_note': sku.status_note})

    applied = [{'id': item['id'], 'row': item['row'], 'kind': item['kind'],
                'sku_id': item['sku_id'] or ids_by_row.get(item['row'])} for item in items]
    event = log(db, user, 'catalog.matrix_applied', {'sha256': sha, 'source': 'catalog_matrix', 'items': applied})
    db.flush()
    return {'sha256': sha, 'items': applied, 'journal_id': event.id, 'journal_url': JOURNAL}


def registry(db, user, only_issues, provider, kind, status, q, offset):
    whole_workspace(user)
    catalog = Catalog(db, user['tenant_id'])
    rows = []
    search = q.strip().casefold()
    for sku in catalog.skus.values():
        sku_kind = catalog.kind(sku)
        if (kind != 'all' and sku_kind != kind) or (status != 'all' and sku.status != status):
            continue
        cards, aliases = catalog.by_sku[sku.id], catalog.aliases[sku.id]
        if provider != 'all' and not any(offer['provider'] == provider for offer in cards):
            continue
        components = [{'id': identity, 'code': catalog.skus[identity].code,
                       'name': catalog.skus[identity].name, 'quantity': amount}
                      for identity, amount in catalog.components[sku.id].items()]
        flags = []
        if sku.status != 'archived':
            if sku_kind != 'component' and not sku.ean:
                flags.append('Не указан штрихкод')
            if sku_kind == 'bundle' and not components:
                flags.append('Не заполнен состав')
            if sku_kind != 'component' and not cards:
                flags.append('Нет привязанных карточек')
        if only_issues and not flags:
            continue
        search_values = [sku.id, sku.code, sku.name, sku.ean or '', *aliases,
                         *(value for offer in cards for value in (offer['article'], offer['external_sku'], offer['product_id'] or ''))]
        if search and not any(search in value.casefold() for value in search_values):
            continue
        rows.append({'id': sku.id, 'version': sku.version, 'code': sku.code, 'name': sku.name,
                     'ean': sku.ean, 'status': sku.status, 'status_reason': sku_lifecycle.state(sku)['reason_label'],
                     'status_note': sku.status_note, 'kind': sku_kind, 'aliases': aliases,
                     'cards': cards, 'components': components, 'issues': flags, 'ff_managed': sku.id in catalog.ff_blocked})
    return {'items': rows[offset:offset + PAGE_SIZE], 'offset': offset, 'total': len(rows),
            'has_more': len(rows) > offset + PAGE_SIZE}


def export(db, user):
    whole_workspace(user)
    catalog = Catalog(db, user['tenant_id'])
    settings = workbook_format(workbook_config(db, user['tenant_id']))
    rows, recipes, recipe_statuses = [], [], {}
    for sku in catalog.skus.values():
        kind = catalog.kind(sku)
        components = catalog.components[sku.id]
        row = {'sku_id': sku.id, 'code': sku.code, 'name': sku.name, 'ean': sku.ean, 'status': settings['status_labels']['main'].get(sku.status, sku.status),
               'kind': 'Комплектация' if components else 'Единица' if kind == 'component' else 'Товар'}
        for provider in ('wb', 'ozon'):
            first = next((offer for offer in catalog.by_sku[sku.id] if offer['provider'] == provider), None)
            if first:
                row[provider + '_article'] = first['article']
                row[provider + '_sku'] = first['external_sku']
        if components:
            recipe_statuses[sku.code] = settings['status_labels']['recipes'].get(sku.status, sku.status)
            recipes.append((sku.code, [(catalog.skus[identity].name, catalog.skus[identity].code, quantity)
                for identity, quantity in sorted(components.items())], [row.get('wb_article'), row.get('ozon_article')]))
        rows.append(row)
    return write_book(rows, recipes, catalog.offers.values(), recipe_statuses=recipe_statuses, settings=settings)


def create_product(db, user, code, name, ean, is_component):
    whole_workspace(user)
    code, ean = catalog_codes.lookup_key(code), valid_ean(ean)
    if len(name.strip()) < 3:
        raise HTTPException(422, 'Укажите название товара')
    try:
        sku = fulfillment.create_product(db, user, code, name.strip(), is_component, ean=ean,
                                         audit_context={'source': 'catalog_matrix_editor'})
        result = {'id': sku.id, 'code': sku.code, 'name': sku.name, 'version': sku.version}
        db.commit()
        return result
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, 'Код или штрихкод уже у другого товара') from None


def valid_ean(ean):
    try:
        return ProductFields.validate_ean((ean or '').strip())
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
