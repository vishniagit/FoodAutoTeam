from decimal import Decimal
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile
import base64

import pytest

from apps.api.services import catalog_extended_export as service
from apps.api.services.sku_matrix import SML, workbook as import_workbook


def read_book(data):
    """Validate independently through the existing strict OOXML import reader."""
    encoded = base64.b64encode(data).decode()
    names = import_workbook(encoded)['sheets']
    for name in names:
        try:
            import_workbook(encoded, name)
        except ValueError as exc:
            # Header-only sheets are valid exports; matrix import requires data.
            assert str(exc) == 'Нет строк данных'
    with ZipFile(BytesIO(data)) as archive:
        return {name: {cell.get('r'): ''.join(cell.itertext()) for cell in
                      ET.fromstring(archive.read(f'xl/worksheets/sheet{index}.xml')).findall(f'.//{{{SML}}}c')}
                for index, name in enumerate(names, 1)}


def sources():
    products = [{'id': 'one', 'code': '0001', 'name': '=HYPERLINK("https://example.invalid")', 'category': 'Еда',
                 'brand': '+Бренд', 'ean': '0000000000000', 'price': Decimal('1234567890.01'), 'cost': Decimal('987.65'), 'stock': 0, 'version': 3}]
    links = [{'sku_id': 'one', 'system': 'onec', 'account': '@Ручная база', 'external_id': '00000-GUID', 'status': 'suggested', 'secret_ref': 'NEVER-EXPORT'}]
    components = [{'bundle_id': 'one', 'component_id': 'component', 'component_code': '0002', 'component_name': 'Компонент', 'component_version': 7, 'quantity': 2, 'cost': 'HIDDEN-COMPONENT-COST'}]
    food = [{'sku_id': 'one', 'version': 2, 'ingredients': 'А'*4000, 'allergens': ['Орехи', 'Молоко'], 'energy_kcal': Decimal('111.10'), 'facts_confirmed': False}]
    metadata = {'format_version': 'catalog-extended-v1', 'as_of': '2026-10-06T01:00:00Z', 'source_hash': 'a'*64, 'selection_count': 1, 'private': 'NEVER-METADATA'}
    return products, links, components, food, metadata


def test_literal_multi_sheet_exact_values_financial_redaction_and_missing_facts():
    data = service.workbook(*sources())
    book = read_book(data)
    assert list(book) == ['Товары', 'Связи', 'Комплекты', 'Пищевые сведения', 'Основание']
    assert book['Товары']['B2'] == '0001'
    assert book['Товары']['C2'].startswith('=HYPERLINK')
    assert book['Товары']['F2'] == '0000000000000'
    assert book['Товары']['J2'] == '1234567890.01'
    assert 'Себестоимость' not in book['Товары'].values()
    assert book['Связи']['D2'] == '00000-GUID' and book['Связи']['E2'] == 'suggested'
    assert book['Комплекты']['E2'] == '7'
    assert book['Пищевые сведения']['D2'] == '["Орехи","Молоко"]'
    assert book['Пищевые сведения']['E2'] == '111.10'
    assert book['Пищевые сведения']['F2'] == ''
    assert book['Пищевые сведения']['O2'] == 'False'
    with ZipFile(BytesIO(data)) as archive:
        xml = b''.join(archive.read(name) for name in archive.namelist())
        assert b'987.65' not in xml and b'HIDDEN-COMPONENT-COST' not in xml
        assert b'NEVER-EXPORT' not in xml and b'NEVER-METADATA' not in xml
        assert not any('external' in name.lower() or 'vba' in name.lower() for name in archive.namelist())
        for index in range(1, 6):
            root = ET.fromstring(archive.read(f'xl/worksheets/sheet{index}.xml'))
            assert not root.findall(f'.//{{{SML}}}f')
            assert all(cell.get('t') == 'inlineStr' for cell in root.findall(f'.//{{{SML}}}c'))
    assert service.workbook(*sources()) == data
    allowed = read_book(service.workbook(*sources(), include_cost=True))
    assert allowed['Товары']['K2'] == '987.65'


def test_mixed_tuple_list_sources_and_empty_sheets():
    products, links, components, food, metadata = sources()
    book = read_book(service.workbook(tuple(products), links, tuple(components), tuple(food), metadata))
    assert 'A2' in book['Пищевые сведения']
    empty = read_book(service.workbook(products, [], [], [], metadata))
    assert all('A2' not in empty[name] for name in ('Связи', 'Комплекты', 'Пищевые сведения'))


@pytest.mark.parametrize('mutation', ['foreign_link', 'foreign_food', 'foreign_bundle', 'duplicate_food', 'duplicate_sku', 'no_sku', 'many_sku', 'invalid_id', 'bad_text', 'too_long', 'too_many_rows'])
def test_inconsistent_or_unsupported_sources_fail_before_download(mutation):
    products, links, components, food, metadata = sources()
    if mutation == 'foreign_link': links[0]['sku_id'] = 'foreign'
    elif mutation == 'foreign_food': food[0]['sku_id'] = 'foreign'
    elif mutation == 'foreign_bundle': components[0]['bundle_id'] = 'foreign'
    elif mutation == 'duplicate_food': food *= 2
    elif mutation == 'duplicate_sku': products *= 2
    elif mutation == 'no_sku': products = []
    elif mutation == 'many_sku': products = [{'id': str(index)} for index in range(501)]
    elif mutation == 'invalid_id': products[0]['id'] = []
    elif mutation == 'bad_text': food[0]['storage'] = 'bad\x00text'
    elif mutation == 'too_long': food[0]['ingredients'] += 'А'
    elif mutation == 'too_many_rows': links *= 5000
    with pytest.raises(ValueError):
        service.workbook(products, links, components, food, metadata)


def test_zip_size_cap_is_fail_closed(monkeypatch):
    monkeypatch.setattr(service, 'MAX_BYTES', 10)
    with pytest.raises(ValueError, match='5 МиБ'):
        service.workbook(*sources())


def test_large_valid_fields_reject_incrementally_before_all_cells(monkeypatch):
    products, _, components, food, metadata = sources()
    links = [{'sku_id': 'one', 'system': '&'*4000, 'account': 'a'*4000,
              'external_id': 'b'*4000, 'status': 'suggested'} for _ in range(4990)]
    calls = []
    original = service._text
    def tracked(value):
        calls.append(1)
        return original(value)
    monkeypatch.setattr(service, '_text', tracked)
    with pytest.raises(ValueError, match='5 МиБ'):
        service.workbook(products, links, components, food, metadata)
    assert len(calls) < 2000  # Far below all 25,000 link cells.


@pytest.mark.parametrize('flag', [1, 'yes', None])
def test_financial_visibility_requires_boolean(flag):
    with pytest.raises(ValueError):
        service.workbook(*sources(), include_cost=flag)
