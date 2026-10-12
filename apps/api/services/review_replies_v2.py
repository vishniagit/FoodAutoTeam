"""Answer templates for buyer reviews and the suggested answer per review.

The site never answers on a marketplace: the manager edits the suggestion,
copies it to the marketplace cabinet and marks the review answered. Default
templates follow the tone of the shop's past answers; the team edits them.
A template may hold several variants separated by a line '---'; a review
always gets the same variant, neighbouring reviews get different ones.
"""
import hashlib
import re
from sqlalchemy import select
from ..workspace_v2_models import WorkspaceReplyTemplate as Template

# Checked in this order; the first matching topic wins.
DEFAULTS = [
    ('safety', 'Безопасность продукта', """Здравствуйте! Нам очень жаль, что так получилось. Безопасность продуктов для нас — главное, поэтому мы уже передали ваш отзыв в отдел контроля качества.
Пожалуйста, напишите нам в вопросах к товару номер заказа и дату изготовления с упаковки, а если сохранилась упаковка — приложите её фото. Мы обязательно разберёмся и свяжемся с вами."""),
    ('damaged', 'Повреждение при доставке', """Здравствуйте! Спасибо, что рассказали об этом, и простите за испорченное впечатление. Товар уходит со склада целым, но при транспортировке упаковка, к сожалению, иногда страдает.
Мы передали информацию на склад и усиливаем упаковку. Если товар пришёл повреждённым, оформите, пожалуйста, возврат через площадку — деньги вернутся полностью.
---
Здравствуйте! Нам очень жаль, что посылка пришла повреждённой. Мы проверяем упаковку перед отправкой, но в пути она не всегда выдерживает нагрузку — уже передали замечание на склад.
Повреждённый товар можно вернуть через площадку, деньги вернутся полностью. Спасибо, что помогаете нам становиться лучше!"""),
    ('question', 'Вопрос покупателя', """Здравствуйте! Спасибо за отзыв и за вопрос. Чтобы ответить точно, нам нужно немного больше деталей — пожалуйста, напишите нам в вопросах к товару, и мы подробно ответим.
Наша миссия — бескомпромиссное качество полезных продуктов, и нам важно, чтобы у вас не оставалось сомнений."""),
    ('taste', 'Замечание о вкусе или консистенции', """Здравствуйте! Спасибо за честный отзыв. Нам жаль, что вкус не совсем пришёлся вам по душе. Мы используем натуральные ингредиенты без сахара, поэтому вкус и консистенция могут отличаться от привычных сладостей.
Ваше замечание мы передали технологу — такие отзывы помогают нам улучшать рецептуру.
---
Здравствуйте! Благодарим за подробный отзыв. Жаль, что вкус или текстура оказались не такими, как вы ожидали. Наши продукты без сахара и лишних добавок, и мы постоянно работаем над рецептурой — ваше замечание уже у технолога.
Будем рады, если попробуете и другие наши вкусы."""),
    ('portion', 'Объём или вес', """Здравствуйте! Спасибо за отзыв и за идею! Вес и объём указаны в карточке товара, и каждая упаковка проходит взвешивание. Мы передали ваше пожелание команде — возможно, скоро появится упаковка побольше.
Спасибо, что вы с нами!"""),
    ('negative', 'Низкая оценка', """Здравствуйте! Нам очень жаль, что товар вас разочаровал. Расскажите, пожалуйста, что именно не понравилось — напишите нам в вопросах к товару. Мы внимательно разбираем каждый такой отзыв и обязательно ответим."""),
    ('neutral', 'Оценка 3', """Здравствуйте! Спасибо за отзыв. Нам жаль, что товар понравился не полностью. Будем благодарны, если расскажете подробнее, что стоит улучшить, — мы читаем каждый отзыв и передаём замечания команде."""),
    ('positive', 'Положительный отзыв', """Здравствуйте! Благодарим вас за выбор наших ЗОЖ-продуктов и высокую оценку! Очень приятно получать такие отзывы — это вдохновляет нас.
Наша миссия — бескомпромиссное качество полезных продуктов при минимальной наценке. Приглашаем в наш магазин: уверены, вы найдёте ещё много вкусного и полезного!
---
Здравствуйте! Спасибо за тёплый отзыв и максимальную оценку! Мы создаём продукты для осознанного питания и счастливы, что вам понравилось.
Ждём вас снова — в нашем магазине много полезных новинок!
---
Здравствуйте! Большое спасибо за отзыв! Для нас важно, что вы оценили баланс вкуса и пользы. Будем рады видеть вас снова — приятных покупок и хорошего настроения!"""),
    ('positive_short', 'Высокая оценка без текста', """Здравствуйте! Спасибо за высокую оценку! Рады, что вам понравилось, — ждём вас снова.
---
Здравствуйте! Благодарим за выбор наших продуктов и отличную оценку! Приятных покупок!"""),
]
TOPICS = {
    'damaged': r'лопн|помят|порван|вскрыт|была открыт|были открыт|разбит|протек|поврежд|брак|раздавл|деформ|рассыпал',
    'question': r'\?|подскажите|скажите|почему|как (?:хранить|готовить|принимать|правильно)',
    'taste': r'невкус|не вкус|тверд|липн|сухо|сухая|сухой|солен|пересол|приторн|горьк|кисл|химоз|привкус|запах|жестк|резин',
    'portion': r'полбанки|недолож|недовес|упаковку побольше|упаковка маленьк|объем мал|мало (?:в|для)',
}
EMPTY = {'', 'без текста'}


def templates(db, tenant):
    """Saved templates and, for codes never edited, the defaults (version 0, not stored)."""
    saved = {t.code: t for t in db.scalars(select(Template).where(Template.tenant_id == tenant))}
    for code, title, text in DEFAULTS:
        if code not in saved: saved[code] = Template(tenant_id=tenant, code=code, title=title, text=text, active=True, version=0)
    order = [code for code, _, _ in DEFAULTS]
    return sorted(saved.values(), key=lambda t: order.index(t.code) if t.code in order else len(order))


def topic(rating, text, safety):
    plain = (text or '').strip().lower().replace('ё', 'е')
    if safety: return 'safety'
    if plain in EMPTY: return 'positive_short' if rating >= 4 else 'negative' if rating <= 2 else 'neutral'
    for code in ('damaged', 'question'):
        if re.search(TOPICS[code], plain): return code
    if rating <= 4 and re.search(TOPICS['taste'], plain): return 'taste'
    if re.search(TOPICS['portion'], plain): return 'portion'
    return 'positive' if rating >= 4 else 'neutral' if rating == 3 else 'negative'


def variant(text, seed):
    parts = [p.strip() for p in re.split(r'\n-{3,}\n', text) if p.strip()]
    return parts[int(hashlib.sha256(seed.encode()).hexdigest(), 16) % len(parts)] if parts else ''


def suggest(by_code, review_id, rating, text, safety, product):
    code = topic(rating, text, safety)
    template = by_code.get(code)
    if not template or not template.active:
        # A switched-off topic falls back to the plain rating template.
        code = 'positive' if rating >= 4 else 'neutral' if rating == 3 else 'negative'
        template = by_code.get(code)
    if not template or not template.active: return None
    name = (product or 'товар').strip()
    return {'template': code, 'title': template.title,
            'text': variant(template.text, review_id).replace('{товар}', name if len(name) <= 40 else 'товар')}
