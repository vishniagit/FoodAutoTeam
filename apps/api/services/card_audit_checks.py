"""Evaluate audit items and attach evidence to the corresponding repair links."""
from collections import Counter
from datetime import timedelta
from decimal import Decimal
from statistics import median
from urllib.parse import quote

from . import calc_settings
from ..report_schemas import ReportPeriod
from ..security import permissions
from . import (
    ads_search, attention_rules, content_quality, content_v2, dd2_attention, funnel_v2,
    lost_revenue, marketplace_price_rules as prices, marketplace_promo_rules as promos,
    price_economics, review_analysis, review_insights_v2,
)
from .card_audit_sources import offer_key
from .explain.common import link
from .offer_units import confirmed_factor
from .product_pulse import ratio

GROUPS = {
    'content': 'Контент', 'search': 'Поиск', 'feedback': 'Отзывы и рейтинг',
    'economics': 'Цена и экономика', 'stock': 'Остатки', 'funnel': 'Воронка',
    'ads': 'Реклама и ставки',
}
CHANNELS = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
FINANCE = 'Доступно ролям с правом просмотра финансов.'
COMPARISON = 'Сравнение с нашими товарами, не с рынком.'
BID_NOTE = 'Рыночной цены мест у нас нет. Используются только ставки и результаты наших кампаний.'
BID_MEDIAN_NOTE = 'По медиане ваших кластеров, не по рынку.'
MARGIN_TARGET_HREF = link('/settings', tab='attention')
SYNC_HREF = link('/settings', tab='synchronizations')
NO_CONTENT = 'Нет сохранённого снимка с данными карточки.'
STATUS_DETAIL = {
    'ok': 'Отклонений по этой проверке нет.',
    'warning': 'Показатель достиг порога внимания.',
    'error': 'Проверка обнаружила критическое отклонение.',
    'no_data': 'Для проверки недостаточно данных.',
    'not_configured': 'Для проверки нужно настроить источник или правило.',
}
D = Decimal


def status(signal):
    if signal is None:
        return 'ok'
    level = signal['level'] if isinstance(signal, dict) else signal.level
    return 'error' if level == 'critical' else 'warning'


def deterioration(change, threshold):
    if change is None:
        return 'no_data'
    if change >= 2 * threshold:
        return 'error'
    return 'warning' if change >= threshold else 'ok'


class Checks:
    def __init__(self, source, key, *, summary_only=False):
        self.s = source
        self.key = key
        self.sku, self.provider = source.skus[key[0]], key[1]
        self.offers = source.offers[key]
        self.config = source.check_settings[self.provider]
        self.summary_only = summary_only
        self.rows = []
        if summary_only:
            self.content_href = self.price_href = self.rates_href = self.stock_href = self.pulse_href = ''
            self.feedback_href = self.bid_href = self.actions_href = self.ads_href = ''
            return
        base = '/products/' + quote(self.sku.id, safe='')
        rights = permissions(source.user)
        self.content_href = (link('/factory', sku=self.sku.id, provider=self.provider) if 'mp_actions.read' in rights
                             else link(base, tab='content', provider=self.provider))
        self.price_href = link(base, tab='economics', provider=self.provider)
        self.rates_href = self.price_href
        self.stock_href = (link('/supply', tab='replenishment', q=self.sku.code, provider=self.provider)
                           if 'procurement.read' in rights else link(base, tab='stocks', provider=self.provider))
        self.pulse_href = link(base, tab='pulse')
        self.feedback_href = (link('/feedback', product=self.sku.id, provider=self.provider)
                              if 'reviews.read' in rights else self.content_href)
        self.bid_href = link('/autopilot', rule='wb:ads_bid')
        self.actions_href = link('/factory', tab='queue')
        self.ads_href = link('/sales', tab='ads', provider='wb')

    def add(self, group, code, title, href, source, *, state='ok', hint=None, evidence=(), impact=None,
            period=None, previous=(), previous_period=None, hint_link=None):
        if self.summary_only:
            self.rows.append({'code': code, 'group': group, 'provider': self.provider,
                              'status': state, 'title': title, 'impact_rub': impact})
            return
        since, until = period or (self.s.window.since, self.s.window.until)
        baseline = self.s.previous
        evidence = [(label, value, since, until) for label, value in evidence]
        before, after = previous_period or (baseline.since, baseline.until)
        evidence.extend((label, value, before, after) for label, value in previous)
        self.rows.append({
            'code': code, 'group': group, 'provider': self.provider, 'status': state,
            'title': title, 'detail': hint or STATUS_DETAIL[state],
            'evidence': [{'source': source, 'label': label, 'value': str(value), 'since': since, 'until': until}
                         for label, value, since, until in evidence if value is not None],
            'impact_rub': impact, 'fix': {'href': href, 'can_create_task': False, 'hint_link': hint_link},
        })

    def content(self):
        s, provider = self.s, self.provider
        source = 'Последняя полная загрузка каталога'
        checks = [
            ('photos', 'Фото', {'no_photos', 'few_photos'}),
            ('description', 'Описание', {'no_description', 'short_description'}),
            ('fields', 'Характеристики', {'missing_fields'}),
            ('video', 'Видео', {'no_video'}),
            ('dimensions', 'Габариты', {'dimensions'}),
        ]
        if provider == 'wb':
            checks.append(('declaration', 'Декларация', {'documents', 'declaration_expired', 'declaration_expiring'}))
        elif provider == 'ozon':
            checks.append(('moderation', 'Модерация Ozon', {'moderation'}))
        for offer in self.offers:
            key = offer_key(offer)
            suffix = ':' + offer.id
            notes, fields, missing = {}, {}, set()
            date = None
            if provider == 'wb' and key in s.wb_cards:
                raw, date = s.wb_cards[key]
                issues, photos, description = content_v2.check(raw, s.at.date(), self.config['document_warning_days'])
                _, decl = content_v2.wb_details(raw, s.at.date(), self.config['document_warning_days'])
                fields = {'photos': photos, 'description': description, 'video': 'Есть' if raw.get('video') else 'Нет',
                          'declaration': decl['verdict']}
                if (raw.get('dimensions') or {}).get('isValid') is None:
                    missing.add('dimensions')
                if not decl['until'] or not decl['number']:
                    missing.add('declaration')
            elif provider == 'ozon' and key in s.ozon_cards:
                raw, content, rating, date = s.ozon_cards[key]
                issues, photos, description = content_v2.check_ozon(raw, content)
                fields = {'photos': photos, 'description': description,
                          'video': 'Нет' if any(c == 'no_video' for c, _ in issues) else 'Есть'}
                if not content:
                    missing.update(('description', 'fields', 'video', 'dimensions'))
                result = content_v2.score(rating)
                actual = result['rating'] if result else None
                needed = [field for group in (result or {}).get('groups', ()) for field in group['improve']]
                self.add('content', 'content_rating'+suffix, 'Рейтинг контента Ozon', self.content_href, 'Снимок рейтинга контента Ozon',
                         state='no_data' if actual is None else 'warning' if actual < self.config['content_low_rating'] else 'ok',
                         hint='Нет оценки Ozon.' if actual is None else ', '.join(dict.fromkeys(needed)) or None,
                         evidence=(('Баллы из 100', actual), ('Порог, баллы', self.config['content_low_rating'])),
                         period=(date.date(), date.date()))
            elif provider == 'ym' and key in s.ym_cards:
                raw, date = s.ym_cards[key]
                issues = []
                for field, value in (('photos', raw.get('pictures')), ('description', raw.get('description')),
                                     ('fields', raw.get('parameterValues')), ('video', raw.get('videos')),
                                     ('dimensions', raw.get('weightDimensions'))):
                    if value is None:
                        missing.add(field)
                    elif not value:
                        issue = {'photos': 'no_photos', 'description': 'no_description', 'fields': 'missing_fields',
                                 'video': 'no_video', 'dimensions': 'dimensions'}[field]
                        issues.append((issue, 'Поле пустое в сохранённой карточке.'))
                    if isinstance(value, (list, str)):
                        fields[field] = len(value)
            else:
                issues = []
                missing.update(code for code, _, _ in checks)
                if provider == 'ozon':
                    self.add('content', 'content_rating'+suffix, 'Рейтинг контента Ozon', self.content_href,
                             'Снимок рейтинга контента Ozon', state='no_data', hint=NO_CONTENT)
            notes.update(issues)
            for code, title, codes in checks:
                problems = [(c, notes[c]) for c in sorted(codes & notes.keys())]
                value = fields.get(code)
                basis = [('Артикул площадки', offer.external_sku)] if date else []
                if value is not None:
                    basis.append((title, value))
                if date and code not in missing:
                    basis.append(('Замечаний', len(problems)))
                if code in missing and (not problems or provider == 'ozon'):
                    state, hint = 'no_data', NO_CONTENT if date is None else 'В снимке отсутствуют данные для проверки.'
                elif problems:
                    state = 'error' if any(content_v2.ISSUES[c][0] == 'error' for c, _ in problems) else 'warning'
                    hint = ' · '.join(content_v2.ISSUES[c][1] + (f' — {value}' if value else '') for c, value in problems)
                else:
                    state, hint = 'ok', None
                self.add('content', code+suffix, title, self.content_href, source, state=state, hint=hint, evidence=basis,
                         period=(date.date(), date.date()) if date else None)

        channel = CHANNELS[provider]
        draft = s.cards.get((self.sku.id, channel))
        rules = s.requirements.get((channel, self.sku.category))
        if not rules or not rules.enabled:
            self.add('content', 'required_attributes', 'Обязательные поля', self.content_href, 'Правила качества контента',
                     state='not_configured', hint='Для категории не включены правила обязательных полей.')
        elif not draft:
            self.add('content', 'required_attributes', 'Обязательные поля', self.content_href, 'Правила качества контента',
                     state='no_data', hint='Нет локальной карточки для применения правил категории.')
        else:
            report = content_quality.evaluate_card(draft, self.sku, rules, s.food.get(self.sku.id))
            self.add('content', 'required_attributes', 'Обязательные поля локальной карточки', self.content_href, 'Правила качества контента',
                     state='error' if report['blocks_approval'] else 'warning' if report['issues'] else 'ok',
                     hint=' · '.join(f'{item["field"]} — {item["message"]}' for item in report['issues']) or None,
                     evidence=(('Версия правил', report['policy_version']), ('Версия карточки', report['card_version']),
                               ('Замечания', len(report['issues']))),
                     period=(draft.updated_at.date(), draft.updated_at.date()))

    def cluster_rows(self):
        for offer in self.offers:
            for (campaign, phrase), facts in self.s.cluster[offer_key(offer)].items():
                current = [row for row in facts if row.day >= self.s.window.since]
                previous = [row for row in facts if row.day < self.s.window.since]
                if current:
                    yield offer, campaign, phrase, current, previous

    def search(self):
        s = self.s
        missing, falls, changes, used = [], [], [], 0
        qualifying = 0
        for offer, campaign, phrase, current, previous in self.cluster_rows():
            data = ads_search.cluster_metrics(phrase, current, (), {}, False, None, None)
            if not (data['orders'] or data['clicks']):
                continue
            qualifying += 1
            if card := s.wb_cards.get(offer_key(offer)):
                used += 1
                if words := ads_search.missing_words(phrase, card[0]):
                    missing.append((data['orders'] or 0, data['clicks'] or 0, campaign, phrase, ', '.join(words)))
            before = ads_search.average_position(previous)
            if not data['orders'] or data['avg_position'] is None or before is None:
                continue
            after = data['avg_position']
            changes.append(after - before)
            if after - before >= self.config['position_drop']:
                falls.append((data['orders'], campaign, phrase, before, after))

        missing.sort(reverse=True)
        falls.sort(reverse=True)
        seo = (link('/insights', tab='seo', sku=self.offers[0].external_sku, account=self.offers[0].account_id)
               if self.provider == 'wb' else self.content_href)
        self.add('search', 'missing_words', 'Слова из поисковых кластеров', self.content_href, 'Кластеры WB и снимок карточки',
                 state='warning' if missing else 'ok' if qualifying and used == qualifying else 'no_data',
                 hint=('Кластерная статистика в этом источнике доступна для WB.' if self.provider != 'wb' else
                       'Проверьте слова из кластеров с заказами или кликами. В карточке нужны только подходящие товару слова.'
                       if missing else 'Нет кластеров с заказами или кликами и сопоставимого контента.' if used != qualifying or not qualifying else None),
                 evidence=[('Кластеры с пропусками', len(missing))] + [(f'{term} · кампания {campaign} · заказы {n} · клики {clicks}', words)
                           for n, clicks, campaign, term, words in missing[:8]] if used else ())
        self.add('search', 'position_drop', 'Падение позиции по кластерам', seo, 'Кластеры WB',
                 state=deterioration(max(changes, default=None), self.config['position_drop']),
                 hint=(f'Сравнение с {s.previous.since:%d.%m.%Y}–{s.previous.until:%d.%m.%Y}.'
                       if changes else 'Нет сопоставимых позиций по кластерам с заказами.'),
                 evidence=([('Порог падения, мест', self.config['position_drop']), ('Сопоставимые кластеры', len(changes))] +
                    [(f'{term} · кампания {campaign} · заказы {n}', f'{before} → {after}')
                     for n, campaign, term, before, after in falls[:8]]) if changes else ())

    def feedback(self):
        s = self.s
        rows = s.feedback[self.key]
        streams = {kind: [s.feedback_sources.get((offer.account_id, kind)) for offer in self.offers]
                   for kind in ('reviews', 'questions')}
        disabled = {kind: all(stream is not None and not stream.enabled for stream in sources)
                    for kind, sources in streams.items()}
        channel = CHANNELS[self.provider]
        reviews_off = f'Загрузка отзывов {channel} выключена в Настройки → Синхронизации.'
        current = [(row, safety) for day, row, safety in rows
                   if s.window.since <= day <= s.window.until and row['rating'] is not None]
        before = [row['rating'] for day, row, _ in rows
                  if s.previous.since <= day <= s.previous.until and row['rating'] is not None]
        stars = [row['rating'] for row, _ in current]
        now_rating, rating_date = s.rating.get(self.key, (None, None))
        rating = now_rating if now_rating is not None else review_insights_v2.average(stars)
        if disabled['reviews'] and rating_date is None:
            self.add('feedback', 'rating', 'Рейтинг на площадке', SYNC_HREF, 'Загруженные отзывы',
                     state='not_configured', hint=reviews_off)
        else:
            self.add('feedback', 'rating', 'Рейтинг на площадке', self.feedback_href,
                     'Снимок рейтинга площадки' if rating_date else 'Среднее сохранённых оценок за окно',
                     state='ok' if rating is not None else 'no_data', hint='Нет оценок площадки за окно.' if rating is None else
                     'Средняя оценка из загруженных отзывов за период.' if not rating_date else 'Последний сохранённый рейтинг площадки.',
                     evidence=(('Оценка из 5', rating), ('Отзывов', len(stars) if stars else None)),
                     period=(rating_date, rating_date) if rating_date else None)
        for kind, label in (('review', 'Отзывы без ответа'), ('question', 'Вопросы без ответа')):
            stream = kind + 's'
            if disabled[stream]:
                hint = reviews_off if kind == 'review' else f'Загрузка вопросов {channel} выключена в Настройки → Синхронизации.'
                self.add('feedback', 'unanswered_'+kind, label, SYNC_HREF, 'Синхронизация площадки',
                         state='not_configured', hint=hint)
                continue
            entries = [row for _, row, _ in rows if row['kind'] == kind]
            unanswered = [signal for row in entries if (signal := dd2_attention.feedback(s.settings, row, s.at))
                          and signal.rule == 'feedback_unanswered']
            covered = all(source is not None and source.enabled and source.last_success_at is not None
                          for source in streams[stream])
            state = status(dd2_attention.strongest(unanswered)) if unanswered or covered else 'no_data'
            config = s.settings.rules['feedback_unanswered']
            self.add('feedback', 'unanswered_'+kind, label,
                     link('/feedback', product=self.sku.id, provider=self.provider, kind=kind, unanswered='true'),
                     'Загруженные обращения и пороги внимания', state=state,
                     hint='Нет подтверждённой загрузки обращений на площадке.' if state == 'no_data' else
                     'Ответьте на обращения старше порога. Проверка включает открытые обращения вне окна.' if unanswered else None,
                     evidence=(('Старше порога', len(unanswered) if covered or unanswered else None),
                               ('Порог предупреждения, дн.', config.serious), ('Критический порог, дн.', config.critical)),
                     period=(min((d for d, row, _ in rows if row['kind'] == kind), default=s.window.since), s.at.date()))
        if disabled['reviews']:
            for code, title in (('negative_share', 'Рост доли оценок 1–3★'), ('complaints', 'Повторяющиеся жалобы')):
                self.add('feedback', code, title, SYNC_HREF, 'Синхронизация площадки',
                         state='not_configured', hint=reviews_off)
            return
        cutoff = calc_settings.get(s.db, s.tenant, 'feedback.negative_rating', self.provider)
        negative = ratio(sum(r <= cutoff for r in stars), len(stars), 100)
        baseline = ratio(sum(r <= cutoff for r in before), len(before), 100)
        available = negative is not None and baseline is not None
        rating_title = f'Рост доли оценок 1–{cutoff}★' if cutoff > 1 else 'Рост доли оценок 1★'
        self.add('feedback', 'negative_share', rating_title, self.feedback_href, 'Загруженные отзывы',
                 state='no_data' if not available else 'warning' if negative-baseline >= self.config['negative_growth_pp'] else 'ok',
                 hint=(f'База сравнения — {s.previous.since:%d.%m.%Y}–{s.previous.until:%d.%m.%Y}.'
                       if available else 'Для сравнения нужны оценки за оба окна.'),
                 evidence=(('Сейчас, %', negative), ('Оценок сейчас', len(stars) if stars else None),
                           ('Порог, п. п.', self.config['negative_growth_pp'])),
                 previous=(('Раньше, %', baseline), ('Оценок раньше', len(before) if before else None)))
        labels = {code: title for code, title, _ in review_insights_v2.THEMES}
        ready = Counter(code for row, safety in current for code in review_insights_v2.themes(row['text'], row['rating'], safety, cutoff)
                        if code in labels)
        reviews = [dict(id=row['id'], sku_id=self.sku.id, text=row['text'] or '', rating=row['rating'],
                        safety_flag=safety) for row, safety in current]
        analysis = review_analysis.analyze({'reviews': reviews, 'total_count': len(reviews), 'lexicon': s.lexicon},
                                           include_evidence=False)
        themes = [(labels[code], count) for code, count in ready.most_common() if count >= 2]
        lexical = [item for item in analysis['clusters'] if item['negative_count'] >= 2]
        self.add('feedback', 'complaints', 'Повторяющиеся жалобы', self.feedback_href, 'Словари тем отзывов',
                 state='warning' if themes or lexical else 'ok' if stars else 'no_data',
                 hint=('Темы определяются по словам и могут пересекаться.' if themes or lexical else
                       'За период нет загруженных отзывов с оценкой.' if not stars else None),
                 evidence=[('Отзывов с оценкой', len(stars))] +
                 [*themes, *((f'{item["name"]} · оценка 1–3★', item['negative_count']) for item in lexical)] if stars else ())

    def economics(self):
        s = self.s
        fixes = {
            'cost': ('Себестоимость', self.price_href, 'История себестоимости SKU'),
            'margin': ('Маржа по текущей цене', self.rates_href, 'Экономика SKU (MS7)'),
            'price_floor': ('Жёсткий минимум цены', self.price_href, 'Правила цен (MS2)'),
            'buyer_target': ('Цена покупателя со скидкой', link('/autopilot', rule=f'{self.provider}:price'), 'Наблюдения скидок и ценовая цель (MS2)'),
            'promo_margin': ('Маржа действующей акции', link('/sales', tab='prices', priceTab='promos'), 'Условия участия в акции (MS4)'),
        }

        def emit(code, state, hint=None, evidence=(), period=None, href=None, hint_link=None):
            title, repair, source = fixes[code]
            self.add('economics', code, title, href or repair, source, state=state, hint=hint, evidence=evidence,
                     period=period, hint_link=hint_link)

        if not s.money:
            for code in fixes:
                emit(code, 'no_data', FINANCE)
            return
        rates = price_economics.resolve_rates(s.economics, self.sku, self.provider)
        day = s.economics.day
        emit('cost', 'ok' if rates.cost else 'error', None if rates.cost else 'Действующая себестоимость в рублях отсутствует.',
             (('Себестоимость, ₽', rates.cost.value), ('Источник', price_economics.source_label(rates.cost.source))) if rates.cost else (),
             (day, day))
        inputs = price_economics.resolved_inputs(rates)
        margin_target = attention_rules.margin_target(s.settings, self.sku.category, s.margin_policies.get(self.sku.id))
        current = [(offer, price) for offer in self.offers if (price := s.current.get(offer_key(offer)))]
        basis = price_economics.source_label(rates.source)
        margins = []
        if inputs:
            for offer, price in current:
                if factor := confirmed_factor(offer):
                    profit, margin = price_economics.margin_at_price(
                        price_economics.resolved_inputs(rates, factor=factor), price[3])
                    margins.append((margin, profit, offer.external_sku, price[0].day))
        margin, profit, external, price_day = min(margins, default=(None, None, None, day))
        threshold = margin_target if margin_target is not None else self.config['margin_min_pct']
        margin_hint = None
        if margin is None:
            margin_state = 'no_data'
            margin_hint = rates.reason or 'Нет подтверждённой цены или коэффициента единиц продажи.'
        elif margin_target is not None:
            signal = attention_rules.evaluate(s.settings, 'profit', margin, target=margin_target, loss=profit)
            margin_state, margin_hint = status(signal), signal.text if signal else None
        elif profit < 0:
            margin_state, margin_hint = 'error', 'Убыток на единицу продажи'
        elif margin < threshold:
            margin_state, margin_hint = 'warning', 'Маржа ниже порога аудита.'
        else:
            margin_state = 'ok'
        emit('margin', margin_state, margin_hint,
             (('Маржа, %', lost_revenue.round_money(margin) if margin is not None else None), ('Порог, %', threshold),
              ('Источник порога', 'Цель правила' if margin_target is not None else 'Порог аудита'),
              ('Прибыль за единицу продажи, ₽', lost_revenue.round_money(profit) if profit is not None else None),
              ('Ставки', basis), ('Оффер', external)), (price_day, price_day),
             hint_link=MARGIN_TARGET_HREF if margin_target is None else None)

        floor = s.floors.get(self.key)
        samples = [(key, s.samples[key]) for offer in self.offers if (key := offer_key(offer)) in s.samples]
        comparable = [(fact, seller, buyer) for key, (fact, seller, buyer) in samples
                      if s.current.get(key) and s.current[key][3] == seller]
        buyer_sample = min(comparable, key=lambda row: row[2], default=None)
        seller = min((price[3] for _, price in current), default=None)
        buyer = buyer_sample[2] if buyer_sample else None
        issue = prices.floor_issue(floor, seller, buyer)
        complete = (len(current) == len(self.offers) and
                    (self.provider == 'ym' or len(comparable) == len(self.offers)))
        emit('price_floor', 'not_configured' if floor is None else 'error' if issue else 'ok' if complete else 'no_data',
             issue or ('Для товара не задан минимум цены.' if floor is None else
                       'Нет сохранённых сопоставимых цен.' if not complete else None),
             (('Минимум, ₽', floor), ('Цена продавца, ₽', seller), ('Цена покупателя, ₽', buyer)), (day, day))
        rule = s.policies.get(('price', self.provider))
        below, targets = [], []
        if rule and rule.settings.get('price_mode') == 'buyer_discount':
            for offer in self.offers:
                config = rule.settings
                raw_target = config.get('target_buyer_price')
                if not raw_target or not matches_rule(rule, offer, self.sku):
                    continue
                target = D(raw_target)
                targets.append(target)
                key = offer_key(offer)
                saved = s.current.get(key)
                sample = s.samples.get(key)
                if saved and sample and sample[1] == saved[3]:
                    _, paid_seller, paid_buyer = sample
                    discounted = paid_buyer < paid_seller or saved[3] < saved[1]
                    below.append((paid_buyer < target and discounted, offer.external_sku, paid_buyer, target, sample[0].day))
                elif saved and saved[3] < saved[1] and saved[3] < target:
                    below.append((True, offer.external_sku, saved[3], target, saved[0].day))
        hits = [item for item in below if item[0]]
        entries = hits or below
        emit('buyer_target', 'not_configured' if not targets else 'warning' if hits else
             'ok' if len(below) == len(targets) else 'no_data',
             'Подтверждённая цена со скидкой ниже цели правила.' if hits else
             'Для товара не задана применимая цель цены покупателя.' if not targets else
             'Нет сохранённых сопоставимых цен.' if len(below) < len(targets) else None,
             [(f'{external} · цена / цель · {observed:%d.%m.%Y}', f'{prices.rubles(value)} / {prices.rubles(limit)}')
              for _, external, value, limit, observed in entries], (day, day))

        promo_rule = s.policies.get(('promo', self.provider))
        promo_values = []
        for offer in self.offers:
            for fact, account, item in s.promo_items[offer_key(offer)]:
                if item['joined'] is not True:
                    continue
                threshold = promos.threshold_for(promo_rule, account, self.sku)
                if threshold is None:
                    threshold = calc_settings.get(s.db, s.tenant, 'prices.promo_margin_pct', self.provider)
                margin = None
                if inputs and item['seller'] is not None and item['seller'] > 0:
                    _, margin = price_economics.margin_at_price(inputs, item['seller'])
                promo_values.append((fact, margin, threshold, promos.attention(margin, threshold)))
        risks = [entry for entry in promo_values if entry[3]]
        complete = all(row[1] is not None and row[2] is not None for row in promo_values)
        emit('promo_margin', 'not_configured' if not promo_values else 'warning' if risks else 'ok' if complete else 'no_data',
             'Участие подтверждено снимком. Маржа ниже порога.' if risks else
             'Нет подтверждённого участия в текущей акции.' if not promo_values else
             'Недостаточно данных для расчёта маржи акции.' if not complete else None,
             [(fact.raw.get('name') or fact.source_id, f'{lost_revenue.round_money(margin)} / {threshold} %')
              for fact, margin, threshold, _ in (risks or promo_values) if margin is not None and threshold is not None],
             (day, day), link('/sales', tab='prices', priceTab='promos', provider=self.provider,
                              promo=risks[0][0].id) if risks else None)

    def stock(self):
        s = self.s
        values = s.loss.get(self.key, ())
        loss = lost_revenue.summarize(s.user, values, s.settings)
        amount, signal = loss['amount']['value'], loss['attention']
        partial = bool(loss['excluded_offers'])
        self.add('stock', 'lost_revenue', 'Упущенная выручка', self.pulse_href, 'Остатки по дням и факты продаж (MS1)',
                 state=status(signal) if signal or amount is not None and not partial else 'no_data',
                 hint=FINANCE if not s.money else loss['amount']['reason'] if amount is None else
                 'Часть офферов без достаточных фактов. Сумма включает только оценённые офферы.' if partial else
                 'Оценка потерь в дни без остатка достигла порога внимания.' if signal else None,
                 evidence=(('Оценка, ₽', amount), ('Упущено, шт.', loss['units']['value']),
                           ('Дни без остатка по офферам', sum(len(row.stockouts) for row in values) if values else None),
                           ('Офферов без оценки', loss['excluded_offers']),
                           ('Порог внимания, ₽', s.settings.rules['lost_revenue'].serious if s.money else None)),
                 impact=D(amount) if signal and amount is not None else None)
        planned = s.supply.get(self.key)
        cover, complete, lead, target, order_now = planned or (None, False, None, None, False)
        hint = None
        if planned is None:
            state, hint = 'no_data', 'Товара нет в расчёте «Что заказать».'
        elif cover is None:
            state, hint = 'no_data', 'Нет свежего остатка или подтверждённой скорости продаж.'
        elif lead and cover < lead:
            state, hint = 'error', 'Запас в кабинете закончится раньше срока поставки.'
        elif lead and order_now:
            state, hint = 'warning', 'В «Что заказать» видна потребность по площадке.'
        elif not lead and cover < target:
            state, hint = 'warning', 'Запас ниже цели из «Что заказать».'
        elif complete:
            state = 'ok'
        else:
            state, hint = 'no_data', 'Не по всем кабинетам есть свежий остаток и подтверждённая скорость продаж.'
        if not lead and target is not None:
            hint = ' '.join(filter(None, (hint, 'Срок поставки не задан.')))
        self.add('stock', 'stock_cover', 'Запас закончится до поставки' if state == 'error' else 'Запас до поставки', self.stock_href, 'Что заказать · остатки, скорость продаж, срок поставки',
                 state=state, hint=hint,
                 evidence=(('Хватит на, дней', round(cover, 1) if cover is not None else None),
                           ('Срок поставки, дн.', lead), ('Цель запаса, дн.', target)),
                 period=s.stock_window)

    def funnel(self):
        s = self.s
        current, previous, dates, baseline, weekly = s.funnel_comparison(self.key)
        peers = [key for key in s.peers[self.provider, s.cohort(self.key)] if key != self.key]
        current_period = ReportPeriod(since=dates[0], until=dates[1])
        conversions = [s.funnel_for(key, current_period)[1] for key in peers]
        comparison = (f'Неделя {dates[0]:%d.%m}–{dates[1]:%d.%m} против {baseline[0]:%d.%m}–{baseline[1]:%d.%m}.'
                      if weekly else f'Предыдущее окно {baseline[0]:%d.%m.%Y}–{baseline[1]:%d.%m.%Y}.')
        for index, (code, label) in enumerate((('cart', 'Карточка → корзина'), ('order', 'Корзина → заказ'))):
            matching = [value[index] for value in conversions if value[index] is not None]
            peer = funnel_v2.median(matching)
            actual, before = current[index], previous[index]
            known = actual is not None and (before is not None or peer is not None)
            drop = max(D(str(value)) - D(str(actual)) for value in (before, peer) if value is not None) if known else None
            self.add('funnel', code, label, link('/sales', tab='funnel', provider=self.provider), 'Снимки воронки площадки',
                     state=deterioration(drop, self.config['conversion_drop_pp']),
                     hint=f'{COMPARISON} ' + (comparison if known or weekly else 'Нет снимка за точное окно или базы сравнения.'),
                     evidence=(('Текущая конверсия, %', actual),
                               ('Медиана своих SKU, %', peer), ('SKU в медиане', len(matching)),
                               ('Порог отставания, п. п.', self.config['conversion_drop_pp'])),
                     period=dates, previous=(('Прошлая конверсия, %', before),), previous_period=baseline)
        returns = s.returns[self.key]
        matching = [s.returns[key] for key in peers if s.returns[key] is not None]
        benchmark = funnel_v2.median(matching)
        signal = attention_rules.evaluate(s.settings, 'returns', returns, target=benchmark)
        self.add('funnel', 'returns', 'Доля возвратов', self.pulse_href, 'Факты продаж и возвратов',
                 state=status(signal) if returns is not None and benchmark is not None else 'no_data',
                 hint=f'{COMPARISON} ' + ('Нужны полное окно продаж и товары того же предмета с продажами.'
                                          if returns is None or benchmark is None else 'Возвраты за окно делятся на продажи за то же окно.'),
                 evidence=(('Доля возвратов, %', returns), ('Медиана своих SKU, %', benchmark), ('SKU в медиане', len(matching))))

    def advertising(self):
        if self.provider != 'wb':
            return
        s = self.s
        data = [row for offer in self.offers for row in s.ads[offer_key(offer)]]
        clusters = sorted(self.cluster_rows(), key=lambda row: (row[0].id, row[1], row[2]))
        if not data and not clusters:
            return
        if not s.money:
            for code, title, href in [('drr', 'ДРР', self.ads_href), ('ad_waste', 'Расход без заказов', self.actions_href),
                                       ('bids', 'Проверка ставок', self.bid_href)]:
                self.add('ads', code, title, href, 'Реклама WB', state='no_data',
                         hint=FINANCE + (' '+BID_NOTE if code == 'bids' else ''))
            return
        drr = ads_search.ad_metrics(data, True)['drr'] if data and all(
            row.amount is not None and row.raw.get('sales', row.raw.get('sum_price')) is not None for row in data) else None
        target = attention_rules.drr_target(s.settings, 'wb', self.sku.category)
        signal = attention_rules.evaluate(s.settings, 'drr', drr, target=target)
        self.add('ads', 'drr', 'ДРР', self.ads_href, 'Реклама WB · расходы и заказы кампаний',
                 state=status(signal) if drr is not None and target is not None else 'no_data',
                 hint='Нет расходов, суммы заказов или цели для расчёта ДРР.' if drr is None or target is None else
                 signal.text if signal else None,
                 evidence=(('ДРР, %', drr), ('Цель, %', target)))
        waste, proposals, other_bids, checked_waste, checked_bids = [], [], [], 0, 0
        costs, fallback = [], []
        policy = s.policies.get(('ads_bid', 'wb'))
        default_cpo = s.ads_config['target_cpo']
        use_median = default_cpo is None and policy is None
        for offer, campaign, phrase, current, previous in clusters:
            key = (offer.account_id, campaign, offer.external_sku, phrase)
            bid = s.bids.get(key)
            state = s.states.get(key)
            metrics = ads_search.cluster_metrics(phrase, current, (), {}, True, state, bid)
            good_orders = all(row.metrics.get('orders') is not None for row in current)
            good_spend = all(row.spend is not None for row in current)
            if good_orders and good_spend:
                checked_waste += 1
                if metrics['orders'] == 0 and metrics['spend'] > 0 and state != 'excluded':
                    waste.append((metrics['spend'], campaign, offer.external_sku, phrase,
                                  attention_rules.evaluate(s.settings, 'ad_cluster_waste', metrics['spend'])))
            if state in ('archived', 'excluded') or not good_orders or not good_spend:
                continue
            config = (policy.settings.get('ads_bid') or {}) if matches_rule(policy, offer, self.sku) else {}
            targets = config if not config.get('campaign_ids') or campaign in config['campaign_ids'] else {}
            position = metrics['avg_position']
            order_cost = metrics['order_cost'] if metrics['orders'] > 0 else None
            if order_cost is not None:
                costs.append(order_cost)
            if not targets and default_cpo is None:
                use_median = True
                if order_cost is not None:
                    fallback.append((campaign, phrase, bid, position, order_cost))
                continue
            if bid is None or position is None:
                continue
            max_position = targets.get('position_max') or s.ads_config['position_max']
            target_cpo = targets.get('target_cpo') or default_cpo
            max_bid = targets.get('max_bid')
            before = ads_search.cluster_metrics(phrase, previous, (), {}, True, state, None)
            historical = before['avg_position'] is not None and all(row.metrics.get('orders') is not None for row in previous)
            high = max_bid is not None and bid >= D(max_bid)
            if high and historical:
                checked_bids += 1
                if position >= before['avg_position'] and metrics['orders'] <= before['orders']:
                    proposals.append((campaign, phrase, bid, position, order_cost, 'Ставка у потолка, позиция и заказы не улучшились'))
                    continue
            if order_cost is not None and target_cpo is not None:
                checked_bids += 1
                if order_cost <= D(target_cpo) and position > D(max_position):
                    proposals.append((campaign, phrase, bid, position, order_cost, 'Низкая позиция при целевой стоимости заказа'))
                    continue
            other_bids.append((campaign, phrase, bid, position, order_cost, 'Наблюдение'))
        baseline = median(costs) if fallback and len(costs) >= 3 else None
        multiplier = self.config['bid_cpo_multiplier']
        if baseline is not None:
            checked_bids += len(fallback)
            for campaign, phrase, bid, position, cost in fallback:
                row = (campaign, phrase, bid, position, cost)
                if cost > baseline * multiplier:
                    proposals.append((*row, 'Кандидат снизить ставку'))
                elif cost <= baseline and position is not None and position > s.ads_config['position_max']:
                    proposals.append((*row, 'Кандидат поднять ставку'))
                else:
                    other_bids.append((*row, 'Наблюдение'))
        waste.sort(key=lambda row: (-row[0], row[1], row[2], row[3]))
        # Each cluster's spend is an observed expense. Count only rows that
        # cross the existing threshold; other clusters remain evidence.
        marked = [row for row in waste if row[4]]
        impact = sum((row[0] for row in marked), D(0)) if marked else None
        self.add('ads', 'ad_waste', 'Кластеры с расходом без заказов', self.actions_href, 'Статистика кластеров WB (MS3)',
                 state=status(dd2_attention.strongest(row[4] for row in marked)) if checked_waste else 'no_data',
                 hint='Проверьте кластеры перед добавлением минус-фраз в черновики.' if waste else
                 'Нет полных фактов расхода и заказов по кластерам.' if not checked_waste else None,
                 evidence=[('Кластеров с полными фактами', checked_waste)] +
                 [(f'{term} · кампания {campaign} · SKU {external}', prices.rubles(spend))
                  for spend, campaign, external, term, _ in waste[:8]] if checked_waste else (), impact=impact)
        bid_hint = BID_MEDIAN_NOTE if use_median else BID_NOTE
        if use_median and baseline is None:
            bid_hint += ' Для медианы нужны минимум 3 кластера с заказами и подтверждённым расходом.'
        elif not checked_bids:
            bid_hint += ' Нет сопоставимых фактов или цели ставки и стоимости заказа.'
        self.add('ads', 'bids', 'Проверка ставок', self.bid_href, 'Снимки ставок и статистика кластеров WB (MS5)',
                 state='warning' if proposals else 'ok' if checked_bids else 'no_data',
                 hint=bid_hint,
                 evidence=([('Кластеров с заказами для медианы', len(costs)), ('Медиана CPO, ₽', baseline),
                            ('Множитель для снижения', multiplier if baseline is not None else None)] if use_median else []) +
                 [(f'{phrase} · кампания {campaign} · {reason}',
                   ' · '.join([f'ставка {prices.rubles(bid)}' if bid is not None else 'ставка неизвестна',
                               f'позиция {position}' if position is not None else 'позиция неизвестна',
                               f'заказ {prices.rubles(cost)}' if cost is not None else 'стоимость заказа неизвестна']))
                  for campaign, phrase, bid, position, cost, reason in (proposals + other_bids)[:8]])


def matches_rule(rule, offer, sku):
    if rule is None:
        return False
    settings = rule.settings
    return ((not settings.get('account_ids') or offer.account_id in settings['account_ids']) and
            (not settings.get('sku_ids') or sku.id in settings['sku_ids']))


