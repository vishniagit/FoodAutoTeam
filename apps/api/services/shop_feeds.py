"""Machine-readable catalog and warehouse feeds."""
import csv
import io
import json
import re
from xml.dom.minidom import Document
from hashlib import sha256

from .onec_stock import MSK
from . import shop_profiles
from .shop import Shop, latest_time, updated_since

XML = 'application/xml'
CSV = 'text/csv'
MEDIA_TYPES = {'catalog.yml': XML, 'catalog.csv': CSV, 'stock.csv': CSV}
XML_INVALID = re.compile(r'[^\x09\x0A\x0D\x20-\uD7FF\uE000-\uFFFD\U00010000-\U0010FFFF]')


def xml_text(value):
    return XML_INVALID.sub('', str(value))


def yml(rows, shop, fields=None):
    doc = Document()

    def append(parent, tag, value=None, **attrs):
        node = doc.createElement(tag)
        for key, val in attrs.items():
            node.setAttribute(key, xml_text(val))
        parent.appendChild(node)
        if value is not None:
            node.appendChild(doc.createTextNode(xml_text(value)))
        return node

    changed = latest_time(*(updated_since(row['updated_at']) for row in rows))
    date = changed or shop.at.replace(hour=0, minute=0)
    root = append(doc, 'yml_catalog', date=date.astimezone(MSK).strftime('%Y-%m-%d %H:%M'))
    store = append(root, 'shop')
    brand = shop.catalog.profile['brand'] or 'SlimTeam'
    append(store, 'name', brand)
    append(store, 'company', brand)
    currencies = append(store, 'currencies')
    append(currencies, 'currency', id='RUR', rate='1')
    categories = append(store, 'categories')
    # Stable IDs across filters, ordering and additions.
    category_ids = {name: str(int.from_bytes(sha256(name.encode()).digest()[:6])) for name in
                    sorted({row.get('category') or 'Без категории' for row in rows})}
    for name, identity in category_ids.items():
        append(categories, 'category', name, id=identity)
    offers = append(store, 'offers')
    for row in rows:
        stock = row.get('fulfillment') or {}
        if fields is None:
            available = row['status'] == 'active' and ('fulfillment' not in shop.scopes or stock.get('quantity', 0) > 0)
        else:
            available = row.get('status', 'active') == 'active' and (
                'fulfillment.quantity' not in fields or stock.get('quantity', 0) > 0)

        offer = append(offers, 'offer', id=row['code'], available='true' if available else 'false')
        if row.get('price') is not None:
            append(offer, 'price', row['price'])
        append(offer, 'currencyId', 'RUR')
        append(offer, 'categoryId', category_ids[row.get('category') or 'Без категории'])
        for photo in row.get('photos', [])[:10]:
            append(offer, 'picture', photo['url'])
        append(offer, 'name', row.get('name') or row['code'])
        if row.get('brand'):
            append(offer, 'vendor', row['brand'])
        if row.get('barcode'):
            append(offer, 'barcode', row['barcode'])
        if row.get('description'):
            description = append(offer, 'description')
            chunks = xml_text(row['description']).split(']]>')
            for index, chunk in enumerate(chunks):
                content = ('>' if index else '') + chunk + (']]' if index < len(chunks) - 1 else '')
                description.appendChild(doc.createCDATASection(content))
        for fact in row.get('facts', []):
            append(offer, 'param', fact['value'], name=fact['name'])
        if row.get('weight_g') is not None:
            append(offer, 'weight', format(row['weight_g'] / 1000, 'g'))
        if 'quantity' in stock:
            append(offer, 'count', stock['quantity'])
    return doc.toxml(encoding='UTF-8')


def csv_cell(value):
    if isinstance(value, str) and (value.startswith(('\t', '\r', '\n')) or value.lstrip().startswith(('=', '+', '-', '@'))):
        return "'" + value
    return value


def barcode_cell(value, excel):
    if excel and value and re.fullmatch(r'[0-9]{8,14}', value):
        return f'="{value}"'
    return csv_cell(value)


def catalog_csv(rows, *, excel=False):
    yield ['Код', 'Штрихкод', 'Название', 'Бренд', 'Категория', 'Цена', 'Остаток', 'Описание',
           *(f'Фото {i}' for i in range(1, 6)), 'Вес, г', 'Статус']
    for row in rows:
        photos = [photo['url'] for photo in row['photos'][:5]]
        yield [csv_cell(row['code']), barcode_cell(row['barcode'], excel),
               *(csv_cell(row[key]) for key in ('name', 'brand', 'category')), row.get('price'),
               (row.get('fulfillment') or {}).get('quantity'), csv_cell(row['description']),
               *photos, *([''] * (5 - len(photos))), row['weight_g'], row['status_label']]


def stock_csv(rows, *, excel=False):
    yield ['Код', 'Штрихкод', 'Остаток', 'Дата снимка']
    for row in rows:
        yield [csv_cell(row['code']), barcode_cell(row['barcode'], excel), row['quantity'], row['as_of']]


def profile_csv(rows, columns, profile, *, excel=False):
    yield [key if profile and profile.csv_headers == 'machine' else field.label
           for key, field in columns.items()]
    for row in rows:
        values = row | (row.get('fulfillment') or {})
        line = []
        for key in columns:
            value = values.get(key)
            if key == 'barcode':
                value = barcode_cell(value, excel)
            elif isinstance(value, (bool, list, dict)):
                value = json.dumps(value, ensure_ascii=False, separators=(',', ':'))
            else:
                value = csv_cell(value)
            line.append(value)
        yield line


def csv_bytes(rows, *, delimiter=';'):
    out = io.StringIO(newline='')
    csv.writer(out, delimiter=delimiter).writerows(rows)
    return out.getvalue().encode('utf-8-sig')


def feed_scope(filename):
    return 'fulfillment' if filename == 'stock.csv' else 'nomenclature'


def generate(db, tenant, scopes, filename, args, *, profile=None):
    stock = filename == 'stock.csv'
    scopes = {'fulfillment'} if stock else scopes
    shop = Shop(db, tenant, scopes, catalog=not stock, feed=True, profile=profile)
    rows = shop.stocks(args, feed=True) if stock else shop.products(args, feed=True)
    return shop, rows


def render(filename, shop, rows, args):
    stock = filename == 'stock.csv'
    required = ('code', 'status') if filename == 'catalog.yml' else ()
    rows, fields = shop.export(rows, args, stock=stock, required=required)
    if filename == 'catalog.yml':
        return yml(rows, shop, fields)
    if fields is not None:
        root, warehouse = shop_profiles.fieldsets(shop.scopes, shop.profile, stock_only=stock,
            requested=args.get('fields'), warehouses=shop.detail)
        encoded = profile_csv(rows, root | warehouse, shop.profile, excel=args.get('excel', False))
        return csv_bytes(encoded, delimiter=shop.profile.csv_delimiter if shop.profile else ';')
    encode = stock_csv if filename == 'stock.csv' else catalog_csv
    return csv_bytes(encode(rows, excel=args.get('excel', False)))
