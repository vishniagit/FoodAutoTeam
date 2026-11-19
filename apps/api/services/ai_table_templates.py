"""T24 template gallery (P1-6): ready tables on the company's own data with AI columns already set up.

One request creates the table, its source rows (latest data, the reader's rights), the AI columns
with rules and examples, and the view — atomically. The same `request_key` returns the same table.
A template is offered only when its source is readable by the user.
"""
from fastapi import HTTPException
from sqlalchemy import select
from ..ai_table_models import AITable, AITableColumn, AITableView
from ..ai_table_schemas import ColumnCreate, ImportApply, TableCreate
from ..security import permissions
from . import ai_tables as tables, ai_table_sync as sync
from .audit import log

TOPICS = ['Вкус', 'Сладость', 'Текстура', 'Упаковка', 'Доставка', 'Цена', 'Состав', 'Срок годности', 'Другое']
TITLE_RULES = ('Название карточки для маркетплейса. Правила: сначала что это за товар, затем главное свойство '
               '(без сахара, протеиновый, хрустящий), затем масса или количество, только если они есть во входе; '
               'без эмодзи, «!», слов прописными буквами, превосходных степеней и обещаний; слова не повторяются; '
               'бренд — только если он есть во входе.')


def ai(key, title, kind, inputs, rule, **config):
    return {'key': key, 'title': title, 'type': 'ai', 'rule': rule,
            'config': {'kind': kind, 'inputs': inputs, 'instruction': rule, **config}}


TEMPLATES = {
    'reviews': {
        'title': 'Отзывы: темы и тональность',
        'outcome': 'Отзывы за 90 дней с тональностью, темами и сутью жалобы — видно, что чинить в первую очередь.',
        'source': 'reviews', 'refresh': 'daily', 'require': ['text'],  # rating-only reviews have nothing to analyse
        'ai': [
            ai('tone', 'Тональность', 'classify', ['text', 'rating'], 'Тональность отзыва покупателя.',
               choices=['Позитив', 'Нейтрально', 'Негатив'],
               example='«Очень вкусно, возьму ещё» → Позитив\n«Пришёл раздавленный» → Негатив'),
            ai('topics', 'Темы', 'tags', ['text'], 'О чём отзыв: одна–три темы из списка. Если ни одна не подходит — «Другое».',
               choices=TOPICS, max_tags=3,
               example='«Приторно сладкий, но мягкий» → Сладость, Текстура\n«Коробка помята, курьер опоздал» → Упаковка, Доставка'),
            ai('complaint', 'Суть жалобы', 'summarize', ['text', 'rating'],
               'В чём жалоба покупателя — одной короткой фразой, без оценок и новых фактов.', max_length=120,
               run_filter=[{'key': 'rating', 'op': 'lte', 'value': '3'}],
               example='«Батончик сухой, орехов почти нет» → Сухой, мало орехов'),
            ai('action', 'Нужно действие?', 'classify', ['text', 'rating'],
               '«Да» — если есть жалоба, вопрос или проблема, на которую команде стоит ответить или что-то проверить; '
               '«Нет» — если это похвала или нейтральный отзыв без просьбы.', choices=['Да', 'Нет'],
               example='«Пришёл без ложки, как есть?» → Да\n«Вкусно, спасибо» → Нет'),
        ],
        'view': {'name': 'Новые сверху', 'sorts': [{'key': 'day', 'direction': 'desc'}]},
        'preview': [('Пришёл раздавленный, упаковка порвана · 1★', 'Негатив · Упаковка, Доставка · Да'),
                    ('Очень вкусно, но сладковато · 4★', 'Позитив · Вкус, Сладость · Нет'),
                    ('Сухой, мало орехов · 3★', 'Негатив · Текстура, Состав · Да')],
    },
    'expenses': {
        'title': 'Расходы: разнести по статьям',
        'outcome': 'Платежи за 90 дней без статьи или в общей статье «Услуги»: ИИ предлагает точную статью из вашего справочника, вы проверяете и принимаете.',
        'source': 'expenses_unassigned', 'refresh': 'daily',
        'ai': [
            ai('article', 'Статья', 'classify', ['counterparty', 'note', 'label'],
               'Статья расхода по контрагенту и назначению платежа. Выбирай только из статей компании; '
               'если по тексту нельзя понять — верни пусто. Сначала сверься с правилами компании (hints).',
               choices='cash_categories', learn_from_accepted=True, hints='cash_categories',
               example='«ООО Вайлдберриз, оплата рекламы» → Реклама\n«Аренда склада за октябрь» → Аренда'),
        ],
        'view': {'name': 'Новые сверху', 'sorts': [{'key': 'day', 'direction': 'desc'}]},
        'preview': [('ИП Петров · дизайн карточек, октябрь', 'Дизайн'),
                    ('ООО Вайлдберриз · продвижение', 'Реклама'),
                    ('Т-Банк · комиссия за обслуживание', 'Обслуживание банка')],
    },
    'seo': {
        'title': 'Карточки: SEO-названия',
        'outcome': 'Для каждого товара — новое название до 60 символов и короткое описание по правилам площадок.',
        'source': 'catalog_cards', 'refresh': 'manual',
        'ai': [
            ai('seo_title', 'Новое название', 'generate', ['name', 'category', 'brand', 'weight', 'ingredients'], TITLE_RULES,
               style='seo_title', max_length=60,
               example='«Батончик протеин шок» + масса 40 → Протеиновый батончик с шоколадом без сахара, 40 г'),
            ai('seo_text', 'Короткое описание', 'generate', ['name', 'category', 'weight', 'ingredients'],
               'Короткое описание для покупателя: 2–3 предложения, что это, вкус и состав, для кого; только факты входа.',
               style='free', max_length=300),
        ],
        'view': {'name': 'Все товары', 'sorts': [{'key': 'code', 'direction': 'asc'}]},
        'preview': [('Зефир фисташка б/с', 'Зефир без сахара в шоколаде, фисташка'),
                    ('Батончик протеин шок 40', 'Протеиновый батончик с шоколадом, 40 г'),
                    ('Мармелад ягодный микс', 'Жевательный мармелад без сахара, ягодный микс')],
    },
    'supplier_prices': {
        'title': 'Прайс поставщика → наши товары',
        'outcome': 'Загрузите прайс поставщика (xlsx или csv) — ИИ найдёт наш товар для каждой позиции.',
        'source': 'file', 'refresh': 'none',
        'ai': [
            ai('our_sku', 'Наш товар (код)', 'match_sku', [], 'Какой наш товар описывает позиция прайса. '
               'Если похожего товара нет — верни пусто, не угадывай.'),
        ],
        'view': {'name': 'Прайс'},
        'preview': [('Зефир в шоколаде б/с 25 г, кор. 20 шт', 's01 · Зефир без сахара в шоколаде'),
                    ('Мармелад жев. ягоды 100г', 's07 · Мармелад ягодный микс'),
                    ('Халва подсолнечная 250 г', 'нет похожего товара')],
    },
    'cost_check': {
        'title': 'Себестоимость: что проверить',
        'outcome': 'ИИ оценивает, где себестоимость похожа на ошибку: нет данных, резкий скачок, давно не обновлялась.',
        'source': 'product_costs', 'refresh': 'daily',
        'ai': [
            ai('check', 'Проверить (0–100)', 'score', ['name', 'cost', 'previous', 'change', 'days'],
               'Насколько срочно проверить себестоимость товара. Высокий балл — нет себестоимости или она нулевая, '
               'резкий скачок относительно прошлой (в полтора раза и больше), себестоимость давно не обновлялась. '
               'Низкий балл — всё выглядит правдоподобно. В причине назови, что именно не так.'),
        ],
        'view': {'name': 'Сначала важное', 'sorts': [{'key': 'change', 'direction': 'desc'}]},
        'preview': [('Зефир фисташка: 31 → 58 ₽ (+87 %)', '90 · скачок почти вдвое'),
                    ('Мармелад микс: себестоимости нет', '95 · нет данных'),
                    ('Батончик протеин: 42 ₽, без изменений', '10 · выглядит нормально')],
    },
}
# «Конкуренты» is not offered: the platform has no source of competitor cards to analyse (watches hold prices only).


def rights(template):
    if template['source'] == 'file': return ('catalog.read',)
    return tuple(sync.spec(template['source'])[1])


def available(user):
    if 'tables.write' not in permissions(user): return []
    return [key for key, t in TEMPLATES.items() if set(rights(t)) <= permissions(user)]


def listing(user):
    tables.allowed(user)
    items = []
    for key in available(user):
        t = TEMPLATES[key]
        source_title = 'Файл поставщика' if t['source'] == 'file' else sync.spec(t['source'])[0]
        items.append({'id': key, 'title': t['title'], 'outcome': t['outcome'], 'source': t['source'], 'source_title': source_title,
                      'columns': [{'title': c['title'], 'kind': c['config']['kind'], 'rule': c['rule']} for c in t['ai']],
                      'preview': [{'input': i, 'result': r} for i, r in t['preview']], 'needs_file': t['source'] == 'file',
                      'refresh': t['refresh']})
    return {'items': items}


def article_choices(db, user):
    """The company's own cash articles for outgoing payments — not invented ones."""
    from .cash_categories import dictionary
    names = []
    for item in dictionary(db, user):
        if item['kind'] in ('marketplace_income', 'other_income', 'unclassified') or item['direction'] == 'in': continue
        name = item['name'].strip()
        if name and name.casefold() not in {n.casefold() for n in names}: names.append(name[:200])
    if not names: raise HTTPException(422, 'В справочнике статей нет статей расходов')
    return names[:200]


def existing(db, user, request_key):
    for obj in db.scalars(select(AITable).where(AITable.tenant_id == user['tenant_id'], AITable.owner == user['id'],
                                                AITable.deleted_at.is_(None)).order_by(AITable.created_at.desc()).limit(500)):
        if (obj.binding or {}).get('request_key') == request_key: return obj
    return None


def name_column(cols, wanted=None):
    text = [c for c in cols if c.type == 'text']
    if wanted:
        found = next((c for c in text if c.key == wanted), None)
        if found is None: raise HTTPException(422, 'Колонка с названием позиции не найдена')
        return found
    if not text: raise HTTPException(422, 'В файле нет текстовой колонки с названием товара')
    return text[0]


def add_ai(db, user, obj, spec, position, inputs=None, choices=None):
    config = {k: v for k, v in spec['config'].items()}
    if inputs is not None: config['inputs'] = inputs
    if config.get('choices') == 'cash_categories': config['choices'] = choices
    body = ColumnCreate(key=spec['key'], title=spec['title'], type='ai', config=config, position=position, width=220)
    tables.validate_config(db, user, obj, body)
    col = AITableColumn(tenant_id=obj.tenant_id, table_id=obj.id, **body.model_dump())
    db.add(col); db.flush()
    tables.ensure_children(db, obj, col)
    return col


def create(db, user, body):
    tables.allowed(user, True)
    template = TEMPLATES.get(body.template)
    if template is None: raise HTTPException(404, 'Шаблон не найден')
    if not set(rights(template)) <= permissions(user): raise HTTPException(403, 'Нет доступа к данным этого шаблона')
    key = str(body.request_key)
    found = existing(db, user, key)
    if found is not None: return found, False
    choices = article_choices(db, user) if any(c['config'].get('choices') == 'cash_categories' for c in template['ai']) else None
    name = body.name or template['title']
    tables.new_change(db)
    if template['source'] == 'file':
        if body.preview is None or body.preview_hash is None: raise HTTPException(422, 'Загрузите файл поставщика')
        from .ai_table_import import apply
        obj = apply(db, user, ImportApply(name=name, preview=body.preview, preview_hash=body.preview_hash))
        cols = tables.columns(db, obj)
        source = name_column(cols, body.input_column)
        position = max((c.position for c in cols), default=0) + 1
        for offset, spec in enumerate(template['ai']):
            add_ai(db, user, obj, spec, position + offset, inputs=[source.key])
        obj.binding = {'target': 'template', 'template': body.template, 'request_key': key}
    else:
        binding = sync.binding_for(db, user, template['source'], 'daily' if template['refresh'] == 'daily' else 'manual')
        obj = tables.create(db, user, TableCreate(name=name, description=template['outcome']))
        cols = sync.source_columns(template['source'])
        for col in cols:
            col.tenant_id, col.table_id = obj.tenant_id, obj.id
            db.add(col)
        db.flush()
        obj.binding = {**binding, 'template': body.template, 'request_key': key, 'require': template.get('require', [])}
        position = len(cols)
        for offset, spec in enumerate(template['ai']):
            add_ai(db, user, obj, spec, position + offset, choices=choices)
        sync.sync(db, user, obj)
    view = template['view']
    db.add(AITableView(tenant_id=obj.tenant_id, table_id=obj.id, name=view['name'], kind='grid', filters=[],
                       sorts=view.get('sorts', []), hidden_columns=[sync.KEY] if template['source'] != 'file' else [],
                       column_widths={}, layout={}))
    tables.changed(db, user, obj, kind='template_created')
    log(db, user, 'table.template_created', {'table_id': obj.id, 'template': body.template})
    return obj, True
