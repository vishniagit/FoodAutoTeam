"""Self-contained integration instructions generated from a key's public contract."""
import json
import re
from html import escape
from types import SimpleNamespace

from ..models import now
from . import shop_feeds, shop_profiles
from .onec_stock import MSK

KEY = 'ВАШ_КЛЮЧ'
PLACEHOLDER_NOTE = 'Ключ выдан при создании. Если он потерян, создайте новый ключ.'
STYLES = '''body{font:16px/1.55 system-ui,sans-serif;color:#202826;max-width:900px;margin:2rem auto;padding:0 1rem}
h1,h2,h3{line-height:1.2}table{width:100%;border-collapse:collapse;margin:1rem 0}
th,td{border:1px solid #b5bdba;padding:.4rem .6rem;text-align:left}pre{background:#f1f4f2;padding:1rem;white-space:pre-wrap;overflow-wrap:anywhere}
@media print{body{margin:0;padding:0}h2,h3{break-after:avoid}tr{break-inside:avoid}}'''


def markdown(value):
    return re.sub(r'([\\`*_{}\[\]()#+!|<>])', r'\\\1', ' '.join(str(value).splitlines()))


class Document:
    def __init__(self, html):
        self.html = html
        self.parts = []

    def heading(self, level, text):
        self.parts.append(f'<h{level}>{escape(text)}</h{level}>' if self.html else '#' * level + ' ' + markdown(text))

    def paragraph(self, text):
        self.parts.append(f'<p>{escape(text)}</p>' if self.html else markdown(text))

    def code(self, content, language='', *, credentials=False):
        if self.html:
            attribute = ' data-shop-credential' if credentials else ''
            block = f'<pre><code{attribute}>{escape(content)}</code></pre>'
        else:
            marker = '<!-- shop-credential -->\n\n' if credentials else ''
            block = f'{marker}```{language}\n{content}\n```'
        self.parts.append(block)

    def table(self, headings, rows):
        if self.html:
            header = ''.join(f'<th scope="col">{escape(value)}</th>' for value in headings)
            body = ''.join('<tr>' + ''.join(f'<td>{escape(value)}</td>' for value in row) + '</tr>' for row in rows)
            self.parts.append(f'<table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table>')
        else:
            def line(values):
                return '| ' + ' | '.join(map(markdown, values)) + ' |'
            self.parts.append('\n'.join([line(headings), line(['---'] * len(headings)), *(line(row) for row in rows)]))

    def finish(self):
        contents = '\n\n'.join(self.parts) + '\n'
        if self.html:
            return f'<!doctype html>\n<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Подключение к данным SlimTeam</title><style>{STYLES}</style><body>{contents}</body></html>\n'
        return contents


def example_value(field, index, status):
    if field.key == 'uid':
        return f'sample-00{index}'
    if field.key == 'code':
        return f'SKU-00{index}'
    if field.key == 'name':
        return f'Учебный товар {index}'
    if field.key == 'barcode' and index == 2:
        return None
    if field.key == 'previous_codes' and index == 2:
        return []
    if field.key == 'status':
        return status
    if field.key == 'status_label':
        return shop_profiles.STATUSES[status]
    if field.key == 'quantity':
        return 25 if status == 'active' and index == 1 else 0
    return field.example


def group_rows(columns):
    groups = {field.key: group.label for group in shop_profiles.GROUPS.values() for field in group.fields}
    return [(groups.get(field.key, 'Служебные поля'), name, field.label, field.type)
            for name, field in columns.items()]


def examples(columns, profile):
    status = 'active' if profile is None else profile.statuses[0]
    data = []
    for index in (1, 2):
        row = {}
        for name, field in columns.items():
            if field.key == 'resume_on' and status != 'paused' or field.key == 'assemblable':
                continue
            value = example_value(field, index, status)
            if field.key == 'quantity' and profile and profile.max_units is not None:
                value = min(value, profile.max_units)
            if name.startswith('fulfillment.'):
                row.setdefault('fulfillment', {})[field.key] = value
            else:
                row[name] = value
        data.append(row)
    return data


def legacy_columns(root, stock, stock_only):
    if stock_only:
        return {key: (root | stock)[key] for key in ('code', 'barcode', 'quantity', 'as_of')}
    return {key: (root | stock)[key] for key in
            ('code', 'barcode', 'name', 'brand', 'category', 'price', 'quantity', 'description', 'photos', 'weight_g', 'status_label')
            if key in root or key in stock}


def columns_for(scopes, profile, *, stock_only, feed):
    root, stock = shop_profiles.fieldsets(scopes, profile, stock_only=stock_only,
                                         warehouses=profile is not None and 'stock_detail' in profile.groups)
    if feed and profile is None:
        return legacy_columns(root, stock, stock_only)
    if stock_only or feed:
        return root | stock
    return root | {f'fulfillment.{key}': field for key, field in stock.items()}


def csv_example(rows, columns, profile, *, stock_only):
    if profile:
        lines = shop_feeds.profile_csv(rows, columns, profile)
    elif stock_only:
        lines = shop_feeds.stock_csv(rows)
    else:
        catalog = [dict(row, photos=row.get('photos', []), fulfillment={'quantity': row.get('quantity')}) for row in rows]
        lines = shop_feeds.catalog_csv(catalog)
    return shop_feeds.csv_bytes(lines, delimiter=profile.csv_delimiter if profile else ';').decode('utf-8-sig')


def yml_example(scopes, profile):
    root, stock = shop_profiles.fieldsets(scopes, profile)
    columns = root | {f'fulfillment.{key}': field for key, field in stock.items()}
    shop = SimpleNamespace(at=now(), catalog=SimpleNamespace(profile={'brand': 'Учебный магазин'}), scopes=scopes)
    rows = examples(columns, profile)
    for row in rows:
        row.setdefault('status', profile.statuses[0] if profile else 'active')
    return shop_feeds.yml(rows, shop, list(columns) if profile else None).decode()


def describe_selection(doc, profile, *, include_paused):
    if profile is not None:
        statuses = ', '.join(shop_profiles.STATUSES[key] for key in profile.statuses)
        components = 'включены' if profile.include_components else 'исключены'
        categories = ', '.join(profile.categories) or 'все категории платформы'
        doc.paragraph(f'Статусы — {statuses}. Компоненты — {components}. Категории — {categories}.')
    else:
        statuses = 'активные и на паузе' if include_paused else 'активные'
        doc.paragraph(f'Профиль по разделам ключа. По умолчанию в каталоге API идут активные товары, в файлах — {statuses}, '
                      'в API остатков также доступны архивные. Все категории платформы, компоненты по запросу include_components=true.')
    doc.paragraph('Исключённые из магазина товары отсутствуют в выдаче.')


def render(*, name, kind, company, base, scopes, profile, rate, allowed_ips, expires_at,
           stop_hours, include_paused, format, day=None):
    doc = Document(format == 'html')
    feed = kind == 'feed'
    catalog = 'nomenclature' in scopes
    stock = 'fulfillment' in scopes
    selected = [(title, only_stock, columns_for(scopes, profile, stock_only=only_stock, feed=feed))
                for enabled, title, only_stock in (
                    (catalog, 'Каталог CSV' if feed else 'Номенклатура JSON', False),
                    (stock, 'Остатки CSV' if feed else 'Остатки JSON', True)) if enabled]
    doc.heading(1, f'Подключение к данным SlimTeam: {name}')
    date = day or now().astimezone(MSK).date()
    doc.paragraph(f'Компания — {company}. Дата — {date:%d.%m.%Y}.')
    doc.heading(2, 'Что передаётся')
    describe_selection(doc, profile, include_paused=include_paused)
    for title, _, columns in selected:
        doc.heading(3, title)
        doc.table(('Группа', 'Поле', 'Описание', 'Тип'), group_rows(columns))
    if feed and catalog:
        doc.paragraph('В YML поля code, category и name соответствуют offer id, categoryId и name. '
                      'Формат также поддерживает price, picture, vendor, barcode, description, param, weight и count '
                      'из групп профиля. Для полного набора полей используйте CSV.')
    doc.heading(2, 'Как забирать данные')
    doc.paragraph(PLACEHOLDER_NOTE)
    doc.paragraph('Остатки опрашивайте раз в 30–60 минут, полный каталог — раз в сутки.')
    if feed:
        filenames = [filename for filename in shop_feeds.MEDIA_TYPES if shop_feeds.feed_scope(filename) in scopes]
        doc.code('\n'.join(f'{base}/feeds/{filename}?key={KEY}' for filename in filenames), credentials=True)
        settings = profile or shop_profiles.default_profile()
        headers = 'машинные' if settings.csv_headers == 'machine' else 'русские'
        doc.paragraph(f'CSV в UTF-8 с BOM, разделитель «{settings.csv_delimiter}», заголовки {headers}. '
                      'Для открытия в Excel добавьте &excel=true, чтобы сохранить нули в начале штрихкода.')
        if profile is None:
            doc.paragraph('В прежнем формате CSV сохраняются заголовки, а колонки без раздела остаются пустыми.')
        if catalog:
            doc.paragraph('YML использует код SKU в offer id. Для отсутствующих названия и категории использует код и «Без категории». '
                          'Теги с ценой и остатком появляются при наличии соответствующих полей. Некоторые импортёры требуют цену.')
    else:
        paths = [path for enabled, path in ((catalog, '/nomenclature'), (stock, '/stock/fulfillment')) if enabled]
        doc.paragraph(f'Базовый адрес — {base}. Передавайте секрет в заголовке X-Api-Key.')
        doc.code('\n'.join(paths))
        address = base + paths[0] + '?limit=100'
        doc.code(f"curl -H 'X-Api-Key: {KEY}' '{address}'", 'sh', credentials=True)
        doc.code(f'import json\nfrom urllib.request import Request, urlopen\n\n'
                 f'request = Request("{address}", headers={{"X-Api-Key": "{KEY}"}})\n'
                 'with urlopen(request) as response:\n    page = json.load(response)', 'python', credentials=True)
        doc.paragraph('Передавайте meta.next_cursor в cursor следующего запроса, пока курсор не станет null. '
                      'Для приращений используйте updated_since (ISO 8601). Для условного запроса передайте ETag в If-None-Match. '
                      'Ответ 304 означает, что выдача не изменилась. Параметр fields принимает имена групп или полей через запятую. '
                      'Он сужает профиль, а meta.fields показывает итоговый состав.')
    doc.heading(2, 'Как сопоставлять товары')
    doc.paragraph('Связывайте товары по постоянному uid. При смене кода SKU прежнее значение появится в previous_codes. '
                  'Штрихкод barcode может отсутствовать. Если товар исчез из полной выгрузки, снимите его с продажи.')
    if stock and (profile is None or 'stock' in profile.groups):
        doc.heading(2, 'Остатки')
        rule = f'просрочка снимка больше {stop_hours} ч обнуляет остаток' if stop_hours else 'обнуление по возрасту снимка отключено'
        cap = f' Потолок по ключу — {profile.max_units} шт.' if profile and profile.max_units is not None else ''
        doc.paragraph(f'quantity — сколько можно продать сейчас. Результат округляется вниз. '
                      f'Неактивный товар отдаётся с нулём. Правило этого ключа — {rule}.{cap} '
                      'as_of — дата снимка, stale — признак его устаревания. Если снимка нет, строк остатков нет.')
    elif stock and 'stock_detail' in profile.groups:
        doc.heading(2, 'Расшифровка остатка')
        doc.paragraph('Исходный остаток, вычеты и распределение по складам рассчитываются по последнему снимку 1С. '
                      'Если снимка нет, строк остатков нет.')
    doc.heading(2, 'Ограничения и ошибки')
    doc.paragraph(f'Лимит — {rate} запросов в минуту. Храните ключ как секрет на сервере магазина и передавайте его только разработчику.')
    if allowed_ips:
        doc.paragraph(f'Разрешённые IP-адреса — {", ".join(allowed_ips)}.')
    if expires_at:
        doc.paragraph(f'Ключ действует до {expires_at:%d.%m.%Y}.')
    doc.table(('Код', 'Что произошло', 'Что делать'), (
        ('401', 'Нужен действующий ключ API', 'Проверьте ключ, срок действия и способ передачи.'),
        ('403', 'Раздел или IP недоступен', 'Проверьте разделы, режим ключа и IP сервера.'),
        ('404', 'Маршрут или товар не найден', 'Проверьте адрес и наличие товара в полной выгрузке.'),
        ('429', 'Превышен лимит запросов', 'Повторите после паузы из Retry-After.'),
    ))
    doc.heading(2, 'Примеры на учебных данных')
    for title, only_stock, columns in selected:
        doc.heading(3, title)
        rows = examples(columns, profile)
        if feed:
            doc.code(csv_example(rows, columns, profile, stock_only=only_stock).rstrip(), 'csv')
        else:
            meta = dict(updated_at=shop_profiles.UPDATED.example, count=2, next_cursor=None)
            if profile:
                meta['fields'] = list(columns)
                snapshot = {field.key: field.example for field in shop_profiles.GROUPS['stock'].fields
                            if field.key in ('as_of', 'stale') and (
                                field.key in columns or f'fulfillment.{field.key}' in columns)}
            else:
                snapshot = dict(as_of='2026-11-29', received_at=shop_profiles.RECEIVED.example,
                                stale=False, articles_unmatched=0) if stock else {}
            if snapshot:
                meta['snapshot'] = snapshot
            doc.code(json.dumps(dict(data=rows, meta=meta), ensure_ascii=False, indent=2), 'json')
    if feed and catalog:
        doc.heading(3, 'Каталог YML')
        doc.code(yml_example(scopes, profile), 'xml')
    doc.heading(2, 'Контакт')
    doc.paragraph('Вопросы — владельцу платформы.')
    return doc.finish()
