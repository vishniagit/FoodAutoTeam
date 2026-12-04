"""Field registry and configuration for store exports."""
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .site_api import SCOPES, SiteError

STATUSES = {'active': 'Активен', 'paused': 'На паузе', 'archived': 'В архиве'}
Status = Literal[*STATUSES]
Purpose = Literal['site', 'shop', 'server']
PURPOSES = {'browser': 'site', 'feed': 'shop', 'server': 'server'}


@dataclass(frozen=True)
class ExportField:
    key: str
    label: str
    type: str
    example: object


@dataclass(frozen=True)
class Group:
    label: str
    scopes: tuple[str, ...]
    fields: tuple[ExportField, ...]


def fields(*values):
    return tuple(ExportField(*value) for value in values)


GROUPS = {
    'ids': Group('Идентификаторы', ('nomenclature', 'fulfillment'), fields(
        ('uid', 'Постоянный идентификатор товара', 'строка', 'sample-001'),
        ('code', 'Текущий код SKU', 'строка', 'SKU-001'),
        ('previous_codes', 'Предыдущие коды SKU', 'массив строк', ['SKU-OLD-001']),
        ('barcode', 'Штрихкод EAN', 'строка или null', '0123456789012'),
    )),
    'basic': Group('Название и статус', ('nomenclature',), fields(
        ('name', 'Название товара', 'строка', 'Учебный товар'),
        ('brand', 'Бренд товара', 'строка', 'Учебный бренд'),
        ('category', 'Категория платформы', 'строка', 'Пример категории'),
        ('status', 'Код статуса товара', 'строка', 'active'),
        ('status_label', 'Статус товара', 'строка', 'Активен'),
        ('resume_on', 'Дата окончания паузы', 'дата или null', '2026-12-10'),
    )),
    'content': Group('Описание и фото', ('nomenclature',), fields(
        ('description', 'Описание товара', 'строка или null', 'Описание учебного товара'),
        ('photos', 'Фотографии товара', 'массив объектов', [{'url': 'https://example.com/photo.jpg'}]),
        ('site_categories', 'Категории магазина', 'массив объектов', [{'slug': 'sample', 'name': 'Пример'}]),
        ('tags', 'Метки для магазина', 'массив объектов', []),
    )),
    'food': Group('Состав, КБЖУ, вес, срок годности', ('nomenclature',), fields(
        ('composition', 'Состав продукта', 'строка или null', 'Овсяные хлопья'),
        ('nutrition', 'КБЖУ на 100 г', 'объект', {'kcal': 350, 'protein_g': 10, 'fat_g': 5, 'carbs_g': 65}),
        ('weight_g', 'Вес, г', 'число или null', 150),
        ('shelf_life', 'Срок годности', 'строка или null', '6 месяцев'),
        ('facts', 'Характеристики для магазина', 'массив объектов', [{'name': 'Вкус', 'value': 'Яблоко'}]),
    )),
    'bundles': Group('Состав наборов', ('nomenclature',), fields(
        ('is_bundle', 'Товар является набором', 'логический', False),
        ('components', 'Состав набора', 'массив объектов', []),
    )),
    'links': Group('Ссылки на площадки', ('nomenclature',), fields(
        ('links', 'Ссылки на карточки товара', 'массив объектов', []),
    )),
    'prices': Group('Цены', ('prices',), fields(
        ('price', 'Цена магазина, ₽', 'целое или null', 390),
        ('marketplace_prices', 'Цены на площадках', 'массив объектов', []),
    )),
    'stock': Group('Остаток для продажи', ('fulfillment',), fields(
        ('quantity', 'Доступно для продажи, шт.', 'целое', 25),
        ('as_of', 'Дата складского снимка', 'дата', '2026-11-29'),
        ('stale', 'Снимок устарел', 'логический', False),
    )),
    'stock_detail': Group('Расшифровка остатка', ('fulfillment',), fields(
        ('on_hand', 'На складе до вычетов', 'целое', 30),
        ('deductions', 'Вычеты из остатка', 'массив объектов', [{'reason': 'reserve', 'quantity': 5, 'label': 'Резерв'}]),
        ('warehouses', 'Остатки по складам', 'массив объектов', [{'name': 'Учебный склад', 'quantity': 30}]),
        ('assemblable', 'Можно собрать наборов', 'целое', 0),
    )),
}
UPDATED = ExportField('updated_at', 'Время последнего изменения', 'дата и время ISO 8601', '2026-11-29T09:00:00Z')
RECEIVED = ExportField('received_at', 'Когда получен снимок 1С', 'дата и время ISO 8601', '2026-11-29T09:00:00Z')
PRESETS = {
    'sku_stock': ('SKU и остатки', ('ids', 'basic', 'stock')),
    'catalog_stock': ('Каталог и остатки', tuple(key for key in GROUPS if key not in ('stock_detail', 'links'))),
    'all': ('Всё', tuple(GROUPS)),
}
GroupKey = Literal[*GROUPS]
STOCK_GROUPS = {key for key, group in GROUPS.items() if group.scopes == ('fulfillment',)}


class ShopProfile(BaseModel):
    model_config = ConfigDict(extra='forbid')

    groups: list[GroupKey] = Field(min_length=1, max_length=len(GROUPS), description='Группы полей для выгрузок магазина')
    statuses: list[Status] = Field(default_factory=lambda: ['active'], min_length=1, max_length=len(STATUSES))
    include_components: bool = False
    categories: list[str] = Field(default_factory=list, description='Пустой список разрешает все категории платформы')
    zero_when_stale: bool | None = Field(None, description='null использует общее правило shop.zero_when_stale_hours')
    max_units: int | None = Field(None, ge=0, le=1000000)
    csv_delimiter: Literal[';', ','] = ';'
    csv_headers: Literal['ru', 'machine'] = 'ru'

    @field_validator('groups', 'statuses')
    @classmethod
    def ordered(cls, values, info):
        order = GROUPS if info.field_name == 'groups' else STATUSES
        return [key for key in order if key in values]

    @field_validator('categories')
    @classmethod
    def category_names(cls, values):
        return sorted({name for name in values if name})


def available(scopes):
    scopes = set(scopes)
    return [key for key, group in GROUPS.items() if scopes.intersection(group.scopes)]


def preset(name, scopes):
    allowed = available(scopes)
    return [key for key in PRESETS[name][1] if key in allowed]


def default_profile():
    return ShopProfile(groups=list(PRESETS['sku_stock'][1]))


def validate(profile, scopes):
    if profile is None:
        return
    if 'ids' not in profile.groups:
        raise SiteError(422, 'required_group', 'Включите обязательную группу «Идентификаторы»')
    scopes = set(scopes)
    for key in profile.groups:
        group = GROUPS[key]
        if not scopes.intersection(group.scopes):
            sections = ' или '.join(f'«{SCOPES[scope]}»' for scope in group.scopes)
            raise SiteError(422, 'group_scope_required', f'Для группы «{group.label}» выдайте ключу раздел {sections}')


def label(profile, scopes):
    if profile is None:
        return 'Все поля выбранных разделов'
    if tuple(profile.groups) == PRESETS['sku_stock'][1]:
        return PRESETS['sku_stock'][0]
    for name in ('catalog_stock', 'all'):
        if profile.groups == preset(name, scopes) and (name != 'catalog_stock' or 'stock' in profile.groups):
            return PRESETS[name][0]
    return f'Свой набор ({len(profile.groups)} групп)'


def fieldsets(scopes, profile, *, stock_only=False, requested=None, warehouses=False):
    """Return ordered field descriptors for the row and its nested fulfillment."""
    root, stock = {}, {}
    tokens = {token.strip() for token in requested.split(',')} if requested is not None else None
    allowed = available(scopes)
    selections = allowed if profile is None else [key for key in profile.groups if key in allowed]
    for key in selections:
        if stock_only and key not in STOCK_GROUPS | {'ids'}:
            continue
        target = stock if key in STOCK_GROUPS else root
        for field in GROUPS[key].fields:
            if profile is None and stock_only and field.key == 'previous_codes':
                continue
            if field.key == 'warehouses' and not warehouses:
                continue
            if (tokens is None or key in tokens or field.key in tokens
                    or target is stock and tokens.intersection(('fulfillment', f'fulfillment.{field.key}'))):
                target[field.key] = field
    if profile is None and 'fulfillment' in scopes and selections:
        if not stock_only and (tokens is None or tokens.intersection(('ids', 'fulfillment'))):
            stock = {key: field for key, field in root.items() if key in ('uid', 'code', 'barcode')} | stock
        if tokens is None or tokens.intersection(('stock', 'fulfillment', 'received_at', 'fulfillment.received_at')):
            stock['received_at'] = RECEIVED
    if not stock_only or profile is not None or requested is not None:
        root[UPDATED.key] = UPDATED
    return root, stock
