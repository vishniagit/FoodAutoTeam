"""Generate escaped SVG with physical dimensions and bounded text layout."""
from html import escape
import textwrap
from fastapi import HTTPException
from sqlalchemy import select
from ..models import SKU
from ..food_models import FoodSpecification
from ..domains.food_specs import presentation


def source(db, tenant, sku_id, lock=False):
    query = select(SKU).where(SKU.tenant_id == tenant, SKU.id == sku_id)
    sku = db.scalar(query.with_for_update().execution_options(populate_existing=True) if lock else query)
    if not sku: raise HTTPException(404, 'Товар не найден')
    spec_query = select(FoodSpecification).where(FoodSpecification.tenant_id == tenant,
                                                FoodSpecification.sku_id == sku_id)
    spec = db.scalar(spec_query.with_for_update().execution_options(populate_existing=True) if lock else spec_query)
    return {'sku': {k: getattr(sku, k) for k in ('id', 'version', 'name', 'code', 'brand', 'ean', 'status')},
            'food': presentation(spec, sku)}


def current(db, row):
    return row.source_snapshot == source(db, row.tenant_id, row.sku_id)


def render(snapshot, width, height, approved=False):
    sku, facts = snapshot['sku'], snapshot['food']
    value = lambda key: str(facts[key]) if facts[key] is not None else 'НЕ УКАЗАНО'
    allergens = 'НЕ ПРОВЕРЕНО' if facts['allergens'] is None else ', '.join(facts['allergens']) or 'отсутствуют (проверено)'
    paragraphs = [
        'ВНУТРЕННИЙ МАКЕТ' if approved else 'ЧЕРНОВИК · НЕ ДЛЯ ПЕЧАТИ',
        sku['name'], 'Бренд: ' + (sku['brand'] or 'не указан'),
        'Состав: ' + value('ingredients'), 'Аллергены: ' + allergens,
        'На 100 г: энергия ' + value('energy_kcal') + ' ккал; белки ' + value('protein_g') +
        ' г; жиры ' + value('fat_g') + ' г; углеводы ' + value('carbs_g') + ' г.',
        'Масса нетто: ' + value('net_weight_g') + ' г.',
        'Срок годности: ' + value('shelf_life_days') + ' дней.',
        'Хранение: ' + value('storage'),
        'Изготовитель: ' + value('manufacturer_name'), 'Адрес: ' + value('manufacturer_address'),
        'Код товара: ' + sku['code'] + (' · EAN: ' + sku['ean'] if sku['ean'] else ''),
        'Дата изготовления и номер партии: заполняются при производстве.',
        'Юридическая проверка маркировки и предпечатная подготовка выполняются отдельно.',
    ]
    if not facts['technical_complete']:
        paragraphs.insert(1, 'СВЕДЕНИЯ НЕПОЛНЫЕ ИЛИ НЕ ПОДТВЕРЖДЕНЫ')
    # A conservative character width reserves space for Cyrillic and wide capitals.
    font, step, margin = 3.2, 4.6, 5
    limit = max(1, int((width - 2 * margin) / (font * .8)))
    lines = []
    for paragraph in paragraphs:
        # XML 1.0 cannot contain control characters; reject, never silently alter facts.
        if any(not (ord(c) in (9, 10, 13) or 0x20 <= ord(c) <= 0xd7ff or
                    0xe000 <= ord(c) <= 0xfffd or 0x10000 <= ord(c) <= 0x10ffff) for c in paragraph):
            raise HTTPException(422, 'Текст содержит недопустимые управляющие символы')
        lines.extend(textwrap.wrap(paragraph, width=limit, break_long_words=True,
                                   break_on_hyphens=False) or [''])
        lines.append('')
    if margin + len(lines) * step > height - margin:
        raise HTTPException(422, 'Текст не помещается: увеличьте размеры этикетки. Сведения не сокращаются автоматически.')
    content = ''.join(f'<text x="{margin}" y="{margin + (i + 1) * step:.1f}">{escape(line)}</text>'
                      for i, line in enumerate(lines))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" '
            f'viewBox="0 0 {width} {height}" role="img"><title>{escape(sku["name"])}</title>'
            f'<desc>SKU v{sku["version"]}; food specification v{facts["version"]}; internal label</desc>'
            f'<rect width="{width}" height="{height}" fill="white"/>'
            f'<g font-family="sans-serif" font-size="{font}" fill="#17242d">{content}</g></svg>')
