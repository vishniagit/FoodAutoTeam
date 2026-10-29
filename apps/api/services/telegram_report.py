"""Compact Monday report: month-to-date sales against the same dates last month.

Revenue and individual SKU rankings come from money_v2, net of returns.
Only fully loaded marketplaces enter the total; unavailable data is never zero.
"""
import json
import urllib.error
import urllib.request
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from html import escape
from . import money_v2
from .marketplace_reports import today as moscow_today

ZERO = Decimal(0)
NAMES = {'wb': 'WB', 'ozon': 'Ozon', 'ym': 'Яндекс Маркет'}
MOVERS = 5
NAME_LENGTH = 60
API = 'https://api.telegram.org'
MONTHS_OF = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')
# Display aliases identify these exact catalogue SKUs, never whole product families.
SKU_NAMES = {
    '1206010216': 'Сгущёнка',
    '1203005106': 'Кедровый микс',
    '1201010215': 'Мармелад ×4',
    '1201010214': 'Мармелад',
    '1201010228': 'Варёная сгущёнка',
    '1201010210': 'Зефир «Пломбир»',
}


def system_user(tenant):
    return {'id': 'system:telegram-report', 'tenant_id': tenant, 'roles': ['head']}


def change(now, was):
    now, was = Decimal(str(now)), Decimal(str(was))
    return float(((now-was)*100/was).quantize(Decimal('.1'), rounding=ROUND_HALF_UP)) if was and was > 0 else None


def last_sunday(today=None):
    today = today or moscow_today()
    return today-timedelta(days=today.weekday()+1)


def month_so_far(db, user, until):
    start = until.replace(day=1)
    prev_end = start-timedelta(days=1)
    prev_start = prev_end.replace(day=1)
    same_end = min(prev_end, prev_start+timedelta(days=(until-start).days))
    # money_v2.previous is the preceding contiguous interval, not the dates we compare here.
    return money_v2.sales(db, user, start, until), money_v2.sales(db, user, prev_start, same_end)


def product_key(product):
    return ('sku', product['id']) if product['id'] else ('offer', product.get('provider'), product['code'])


def short_name(product):
    name = SKU_NAMES.get(product['code']) if product['id'] else None
    name = name or product['name']
    return name if len(name) <= NAME_LENGTH else name[:NAME_LENGTH-1].rstrip()+'…'


def report(db, tenant, until=None):
    """Month through the last closed Sunday by default; an explicit date is supported for previews."""
    until = until or last_sunday()
    current, earlier = month_so_far(db, system_user(tenant), until)
    previous_products = {product_key(p): p for p in earlier['products']}
    previous_keys = Counter(product_key(p) for p in earlier['products'])
    current_keys = Counter(product_key(p) for p in current['products'])
    channels = []
    for provider, name in NAMES.items():
        rows = [p for p in current['providers'] if p['provider'] == provider]
        if not rows: continue
        before_rows = [p for p in earlier['providers'] if p['provider'] == provider]
        complete = all(p['complete'] for p in rows)
        previous_complete = bool(before_rows) and all(p['complete'] for p in before_rows)
        now = sum((Decimal(p['current']['net']) for p in rows), ZERO) if complete else None
        before = sum((Decimal(p['current']['net']) for p in before_rows), ZERO) if previous_complete else None
        ranked = sorted((p for p in current['products'] if Decimal(p['channels'].get(provider, {}).get('revenue', '0')) > 0),
                        key=lambda p: (-Decimal(p['channels'][provider]['revenue']), p['code'], p['name'])) if complete else []
        leaders = []
        for product in ranked[:MOVERS]:
            key = product_key(product)
            old = previous_products.get(key, {})
            amount = Decimal(product['channels'][provider]['revenue'])
            was = Decimal(old.get('channels', {}).get(provider, {}).get('revenue', '0'))
            comparable = previous_complete and current_keys[key] == 1 and previous_keys[key] <= 1
            leaders.append({'name': short_name(product), 'code': product['code'], 'now': amount,
                            'before': was if comparable else None, 'change': change(amount, was) if comparable else None})
        channels.append({'provider': provider, 'name': name, 'now': now, 'before': before, 'complete': complete,
                         'previous_complete': previous_complete, 'change': change(now, before) if complete and previous_complete else None,
                         'leaders': leaders})
    available = [p for p in channels if p['complete']]
    total_now = sum((p['now'] for p in available), ZERO) if available else None
    total_before = sum((p['before'] for p in available), ZERO) if available and all(p['previous_complete'] for p in available) else None
    return {'since': current['since'], 'until': current['until'], 'previous_since': earlier['since'], 'previous_until': earlier['until'],
            'complete': bool(channels) and all(p['complete'] and p['previous_complete'] for p in channels), 'channels': channels,
            'total': {'name': ' + '.join(p['name'] for p in available) or 'Итого', 'now': total_now, 'before': total_before,
                      'change': change(total_now, total_before) if total_now is not None and total_before is not None else None}}


def money(value):
    value = Decimal(value)
    if abs(value) >= 1_000_000: text, unit = f'{value/1_000_000:.2f}'.rstrip('0').rstrip('.'), ' млн'
    elif abs(value) >= 100_000: text, unit = f'{value/1000:.0f}', ' тыс.'
    else: text, unit = f'{value:,.0f}'.replace(',', '\u202f'), ''
    return text.replace('.', ',').replace('-', '−')+unit+' ₽'


def percent(value):
    if value is None: return 'нет сравнения'
    arrow = '↑' if value > 0 else '↓' if value < 0 else '→'
    return arrow+' '+f'{abs(value):.1f}'.removesuffix('.0').replace('.', ',')+'%'


def period(since, until):
    since, until = date.fromisoformat(str(since)), date.fromisoformat(str(until))
    return f'{since.day}–{until.day} {MONTHS_OF[until.month-1]}'


def plain_html(r):
    lines = [f'📊 <b>Продажи · {period(r["since"], r["until"])}</b>',
             f'Сравнение с {period(r["previous_since"], r["previous_until"])}', '']
    total = r['total']
    lines.append(f'<b>{escape(total["name"])} — {money(total["now"])} {percent(total["change"])}</b>' if total['now'] is not None else '<b>Итого — нет данных.</b>')
    for channel in r['channels']:
        name = escape(channel['name'])
        lines.append(f'{name} — {money(channel["now"])} {percent(channel["change"])}' if channel['complete'] else f'{name} — отчёт продаж пока недоступен.')
    if r.get('comment'):
        lines.extend(['', f'🤖 <i>{escape(r["comment"])}</i>'])
    for channel in r['channels']:
        if not channel['leaders']: continue
        lines.extend(['', f'<b>Топ SKU {escape(channel["name"])}</b>'])
        lines.extend(f'• {escape(p["name"])} {percent(p["change"])}' for p in channel['leaders'])
    return '\n'.join(lines)


# Telegram Bot API

class TelegramError(Exception):
    def __init__(self, status, description):
        super().__init__(f'Telegram {status}: {description}')
        self.status = status


def call(token, method, payload, *, base=API, timeout=30):
    request = urllib.request.Request(f'{base.rstrip("/")}/bot{token}/{method}', data=json.dumps(payload).encode(),
                                     headers={'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response: body = json.loads(response.read())
    except urllib.error.HTTPError as error:
        try: body = json.loads(error.read())
        except ValueError: body = {'description': error.reason}
        raise TelegramError(error.code, body.get('description', '')) from None
    if not body.get('ok'): raise TelegramError(body.get('error_code', 0), body.get('description', ''))
    return body['result']


def destination(target):
    """'-100123' or '-100123:45' (a forum topic) → sendMessage parameters."""
    chat, _, topic = str(target).partition(':')
    return {'chat_id': chat, **({'message_thread_id': int(topic)} if topic else {})}


def send(token, target, r, *, base=API):
    """One standard HTML message per target; no second delivery method or retry."""
    call(token, 'sendMessage', {**destination(target), 'text': plain_html(r), 'parse_mode': 'HTML',
                               'link_preview_options': {'is_disabled': True}}, base=base)
    return 'sendMessage'


def chats(token, *, base=API):
    """Chats and forum topics the bot was added to or written in (last 24 hours), as targets for TELEGRAM_REPORT_CHAT_IDS."""
    found = {}
    for update in call(token, 'getUpdates', {'allowed_updates': ['message', 'my_chat_member', 'channel_post']}, base=base):
        for key in ('message', 'my_chat_member', 'channel_post'):
            item = update.get(key) or {}
            chat = item.get('chat')
            if not chat: continue
            title = chat.get('title') or ' '.join(filter(None, (chat.get('first_name'), chat.get('last_name')))) or chat.get('username')
            row = {'target': str(chat['id']), 'type': chat.get('type'), 'title': title}
            if key == 'my_chat_member': row['bot_status'] = (item.get('new_chat_member') or {}).get('status')
            found.setdefault(row['target'], {}).update(row)
            if item.get('is_topic_message') and item.get('message_thread_id'):
                topic = ((item.get('reply_to_message') or {}).get('forum_topic_created') or {}).get('name')
                target = f'{chat["id"]}:{item["message_thread_id"]}'
                found[target] = {'target': target, 'type': 'topic', 'title': f'{title} / {topic or "тема " + str(item["message_thread_id"])}'}
    return list(found.values())
