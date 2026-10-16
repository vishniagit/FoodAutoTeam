"""Weekly sales report for Telegram, sent on Mondays for the week that ended yesterday.

The numbers are the ones the site shows: revenue net of returns from the
sales overview (money_v2), the month so far against the same days of the
previous month and the forecast from the month page (month_v2), categories
from the product card, what needs attention from the morning brief and WB
ads from the ads page. The message is a Telegram rich message (Bot API 10.1+:
headings, tables, collapsible details) with no links to the site; when the
Bot API refuses it, the same summary goes out as a plain HTML message without
the tables. A target is a chat id, or `chat id:topic id` for a forum topic.
"""
import json
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from html import escape
from sqlalchemy import select
from ..models import SKU
from . import ads_v2, brief_v2, money_v2, month_v2, signals_v2
from .marketplace_reports import today as moscow_today

ZERO = Decimal(0)
NAMES = {'wb': 'WB', 'ozon': 'Ozon'}
ORDER = list(NAMES)
NO_CATEGORY = 'Без категории'
# A category is named in the summary from 3 % of the marketplace's revenue and a change of 15 % or more.
CATEGORY_SHARE = Decimal('0.03')
CATEGORY_STEP = 15
MOVERS = 5
NAME_LENGTH = 60
TONES = {'error': '🔴', 'warning': '🟡', 'success': '🟢'}
API = 'https://api.telegram.org'
MONTHS = month_v2.MONTHS
MONTHS_TO = ('январю', 'февралю', 'марту', 'апрелю', 'маю', 'июню', 'июлю', 'августу', 'сентябрю', 'октябрю', 'ноябрю', 'декабрю')
MONTHS_OF = ('января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря')


def system_user(tenant):
    return {'id': 'system:telegram-report', 'tenant_id': tenant, 'roles': ['head']}


def change(now, was):
    return round(float((now-was)*100/was), 1) if was else None


def last_sunday(today=None):
    today = today or moscow_today()
    return today-timedelta(days=today.weekday()+1)


def month_so_far(db, user, until):
    """Sales of the month to until and of the same days of the previous month, as on the month page."""
    start = until.replace(day=1)
    prev_end = start-timedelta(days=1)
    prev_start = prev_end.replace(day=1)
    same_end = min(prev_end, prev_start+timedelta(days=(until-start).days))
    return money_v2.sales(db, user, start, until), money_v2.sales(db, user, prev_start, same_end)


def net(view):
    return Decimal(view['net'])


def channels(current, earlier):
    """{provider: (now, before)} plus 'total', revenue net of returns."""
    before = {p['provider']: net(p['current']) for p in earlier['providers']}
    out = {p['provider']: (net(p['current']), before.get(p['provider'], ZERO)) for p in current['providers']}
    out['total'] = (net(current['total']['current']), net(earlier['total']['current']))
    return out


def categories(db, tenant, current, earlier):
    """{category: {provider: [now, before]}} from the products of both periods."""
    ids = {p['id'] for d in (current, earlier) for p in d['products'] if p['id']}
    names = {s.id: s.category or NO_CATEGORY for s in db.scalars(select(SKU).where(SKU.tenant_id == tenant, SKU.id.in_(ids)))} if ids else {}
    out = defaultdict(lambda: defaultdict(lambda: [ZERO, ZERO]))
    for i, d in enumerate((current, earlier)):
        for p in d['products']:
            for provider, c in p['channels'].items():
                out[names.get(p['id'], NO_CATEGORY)][provider][i] += Decimal(c['revenue'])
    return out


def notable(cats, totals):
    """Per marketplace: categories that fell and grew, the largest change first."""
    out = {}
    for provider, (total, _) in totals.items():
        if provider == 'total': continue
        moved = []
        for name, by in cats.items():
            now, was = by.get(provider, (ZERO, ZERO))
            pct = change(now, was)
            if max(now, was) >= total*CATEGORY_SHARE and pct is not None and abs(pct) >= CATEGORY_STEP: moved.append((name, pct))
        out[provider] = {'down': sorted((m for m in moved if m[1] < 0), key=lambda m: m[1]),
                         'up': sorted((m for m in moved if m[1] > 0), key=lambda m: -m[1])}
    return out


def short(name):
    return name if len(name) <= NAME_LENGTH else name[:NAME_LENGTH-1].rstrip()+'…'


def report(db, tenant, until=None):
    """Everything the message says, for the week Monday–Sunday ending at until (last Sunday by default)."""
    user = system_user(tenant)
    until = until or last_sunday()
    since = until-timedelta(days=6)
    week = money_v2.sales(db, user, since, until)
    current, earlier = month_so_far(db, user, until)
    month = channels(current, earlier)
    before_current, before_earlier = month_so_far(db, user, until-timedelta(days=7))
    cats = categories(db, tenant, current, earlier)
    forecast = month_v2.report(db, user, until)
    closed = month_v2.report(db, user, until.replace(day=1)-timedelta(days=1)) if forecast['elapsed'] < 7 else None
    products = [p for p in week['products'] if p['revenue'] != '0' or p['previous_revenue'] != '0']
    moves = sorted(products, key=lambda p: Decimal(p['revenue'])-Decimal(p['previous_revenue']))
    result = {
        'since': str(since), 'until': str(until), 'complete': week['complete'] and week['previous_complete'] and current['complete'] and earlier['complete'],
        'week': [{'provider': p['provider'], 'name': NAMES.get(p['provider'], p['name']), 'now': net(p['current']), 'before': net(p['previous']),
                  'units': p['current']['units'], 'returns': p['current']['returns'], 'complete': p['complete']} for p in sorted(week['providers'], key=lambda p: ORDER.index(p['provider']) if p['provider'] in ORDER else len(ORDER))],
        'week_total': {'now': net(week['total']['current']), 'before': net(week['total']['previous']),
                       'units': week['total']['current']['units'], 'returns': week['total']['current']['returns']},
        'month': {'since': current['since'], 'until': current['until'], 'previous_since': earlier['since'], 'previous_until': earlier['until'],
                  'channels': month, 'last_week': change(*channels(before_current, before_earlier)['total'])},
        'categories': {name: {p: tuple(v) for p, v in by.items()} for name, by in cats.items()},
        'notable': notable(cats, month),
        'forecast': {'month': forecast['month'], 'year': forecast['year'], 'days': forecast['days'], 'elapsed': forecast['elapsed'],
                     'value': Decimal(forecast['total']['forecast']), 'previous_month': Decimal(forecast['total']['previous_month']),
                     'vs_previous_month': forecast['total']['vs_previous_month'], 'previous_name': forecast['previous']['month']},
        'closed': {'month': closed['month'], 'value': Decimal(closed['total']['so_far']), 'vs_previous_month': change(Decimal(closed['total']['so_far']), Decimal(closed['total']['previous_month']))} if closed else None,
        'leaders': [{'name': short(p['name']), 'revenue': Decimal(p['revenue']), 'units': p['units']} for p in products[:MOVERS]],
        'down': [{'name': short(p['name']), 'now': Decimal(p['revenue']), 'before': Decimal(p['previous_revenue'])} for p in moves[:MOVERS] if Decimal(p['revenue']) < Decimal(p['previous_revenue'])],
        'up': [{'name': short(p['name']), 'now': Decimal(p['revenue']), 'before': Decimal(p['previous_revenue'])} for p in reversed(moves[-MOVERS:]) if Decimal(p['revenue']) > Decimal(p['previous_revenue'])],
        'attention': brief_v2.brief(db, user)['attention'],
        'stockouts': [short(p['name']) for p in signals_v2.overview(db, user)['stockouts']][:MOVERS],
        'ads': ads_v2.overview(db, user).get('summary'),
    }
    return result


# Formatting

def money(value):
    value = Decimal(value)
    if abs(value) >= 1_000_000: text, unit = f'{value/1_000_000:.2f}'.rstrip('0').rstrip('.'), ' млн'
    elif abs(value) >= 100_000: text, unit = f'{value/1000:.0f}', ' тыс.'
    else: text, unit = f'{value:,.0f}'.replace(',', '\u202f'), ''
    return text.replace('.', ',').replace('-', '−')+unit+' ₽'


def number(value):
    return f'{value:,}'.replace(',', ' ')


def percent(value, arrow=True):
    if value is None: return 'нет данных'
    text = f'{value:+.1f}'.removesuffix('.0') if value else '0'
    text = text.replace('-', '−').replace('.', ',')+' %'
    return (sign(value)+' ' if arrow else '')+text


def sign(value):
    return '⬆️' if value and value > 0 else '⬇️' if value and value < 0 else '➖'


def day(value):
    return date.fromisoformat(str(value)).strftime('%d.%m')


def summary_lines(r):
    """The short summary, as in the report the team writes by hand: (text, bold) pairs, plain text."""
    m, f = r['month'], r['forecast']
    lines = [f'Динамика продаж с начала месяца ({day(m["since"])}–{day(m["until"])} / {day(m["previous_since"])}–{day(m["previous_until"])}):']
    for p in r['week']:
        pct = change(*m['channels'].get(p['provider'], (ZERO, ZERO)))
        lines.append(f'{sign(pct)} {p["name"]} {percent(pct, arrow=False)}')
    total = f'Общее: {percent(change(*m["channels"]["total"]), arrow=False)}'
    if m['last_week'] is not None: total += f' (на прошлой неделе было {percent(m["last_week"], arrow=False)})'
    lines.append(total)
    for p in r['week']:
        moved = r['notable'].get(p['provider'], {})
        if moved.get('down'): lines.append(f'⬇️ {p["name"]}: падают '+', '.join(f'{n} {percent(v, arrow=False)}' for n, v in moved['down'][:4]))
        if moved.get('up'): lines.append(f'⬆️ {p["name"]}: растут '+', '.join(f'{n} {percent(v, arrow=False)}' for n, v in moved['up'][:4]))
    if r['closed']:
        c = r['closed']
        lines.append(f'Итог за {c["month"]}: {money(c["value"])}'+(f' ({percent(c["vs_previous_month"], arrow=False)} к месяцу до него)' if c['vs_previous_month'] is not None else ''))
    if f['elapsed'] >= f['days']:
        lines.append(f'Итог {MONTHS_OF[MONTHS.index(f["month"])]}: {money(f["value"])}')
    else:
        lines.append(f'По прогнозу за {f["days"]} {"день" if f["days"] % 10 == 1 else "дней"} {MONTHS_OF[MONTHS.index(f["month"])]} выходим на {money(f["value"])}'
                     + (f' ({percent(f["vs_previous_month"], arrow=False)} к {MONTHS_TO[MONTHS.index(f["previous_name"])]})' if f['vs_previous_month'] is not None else ''))
    return lines


def attention_lines(r):
    out = []
    for a in r['attention']:
        text = f'{TONES.get(a["tone"], "•")} {a["title"]} — {a["note"]}'
        if a['key'] == 'stockouts' and r['stockouts']: text += ': '+'; '.join(r['stockouts'])
        out.append(text)
    ads = r['ads']
    if ads and Decimal(ads.get('spend') or 0):
        text = f'📣 Реклама WB: {money(ads["spend"])} за неделю ({percent(change(Decimal(ads["spend"]), Decimal(ads["spend_before"] or 0)), arrow=False)})'
        if ads.get('drr') is not None: text += f', ДРР {str(ads["drr"]).replace(".", ",")} %'
        out.append(text+f', заказов с рекламы {ads["orders"]}')
    return out


def rich_html(r):
    """The rich message: summary, week table, attention, then collapsible details."""
    e = escape
    parts = [f'<h3>📊 Продажи за неделю {day(r["since"])}–{day(r["until"])}</h3>']
    if not r['complete']: parts.append('<p>⚠️ <i>Продажи за часть дней ещё не загружены — цифры могут измениться.</i></p>')
    lines = summary_lines(r)
    parts.append('<p>'+'<br>'.join(f'<b>{e(l)}</b>' if l.startswith(('Общее', 'По прогнозу', 'Итог ')) else e(l) for l in lines)+'</p>')
    rows = ''.join(f'<tr><td>{e(p["name"])}</td><td align="right">{e(money(p["now"]))}</td><td align="right">{e(percent(change(p["now"], p["before"])))}</td>'
                   f'<td align="right">{number(p["units"])}</td><td align="right">{number(p["returns"])}</td></tr>' for p in r['week'])
    t = r['week_total']
    rows += (f'<tr><td><b>Итого</b></td><td align="right"><b>{e(money(t["now"]))}</b></td><td align="right"><b>{e(percent(change(t["now"], t["before"])))}</b></td>'
             f'<td align="right"><b>{number(t["units"])}</b></td><td align="right"><b>{number(t["returns"])}</b></td></tr>')
    parts.append('<h4>Неделя к прошлой</h4><table bordered striped compact><tr><th></th><th>Выручка</th><th>К прошлой</th><th>Шт</th><th>Возвраты</th></tr>'+rows+'</table>')
    attention = attention_lines(r)
    if attention: parts.append('<h4>Требует внимания</h4><ul>'+''.join(f'<li>{e(t)}</li>' for t in attention)+'</ul>')
    providers = [p['provider'] for p in r['week']]
    cats = sorted(r['categories'].items(), key=lambda c: -sum(v[0] for v in c[1].values()))
    cell = lambda v: f'{e(money(v[0]))}<br>{e(percent(change(*v), arrow=False))}' if v[0] or v[1] else '—'
    rows = ''.join('<tr><td>'+e(name)+'</td>'+''.join(f'<td align="right">{cell(by.get(p, (ZERO, ZERO)))}</td>' for p in providers)
                   + f'<td align="right">{cell((sum(v[0] for v in by.values()), sum(v[1] for v in by.values())))}</td></tr>' for name, by in cats)
    head = ''.join(f'<th>{e(NAMES.get(p, p))}</th>' for p in providers)
    parts.append(f'<details><summary>Категории с начала месяца</summary><table bordered striped compact><tr><th>Категория</th>{head}<th>Всего</th></tr>{rows}</table></details>')

    def products(items):
        return '<table bordered striped compact><tr><th>Товар</th><th>Неделя</th><th>Была</th></tr>'+''.join(
            f'<tr><td>{e(p["name"])}</td><td align="right">{e(money(p["now"]))}</td><td align="right">{e(money(p["before"]))}</td></tr>' for p in items)+'</table>'
    if r['down'] or r['up']:
        body = (f'<p><b>Упали сильнее всего</b></p>{products(r["down"])}' if r['down'] else '')+(f'<p><b>Выросли сильнее всего</b></p>{products(r["up"])}' if r['up'] else '')
        parts.append(f'<details><summary>Товары: что изменилось за неделю</summary>{body}</details>')
    if r['leaders']:
        rows = ''.join(f'<tr><td>{e(p["name"])}</td><td align="right">{e(money(p["revenue"]))}</td><td align="right">{number(p["units"])}</td></tr>' for p in r['leaders'])
        parts.append(f'<details><summary>Лидеры недели</summary><table bordered striped compact><tr><th>Товар</th><th>Выручка</th><th>Шт</th></tr>{rows}</table></details>')
    parts.append('<footer>Выручка — по цене продавца за вычетом возвратов, как на странице «Продажи». Прогноз — по темпу последних 14 дней с учётом дней недели.</footer>')
    return ''.join(parts)


def plain_html(r):
    """The same summary for sendMessage (parse_mode HTML) when rich messages are refused."""
    e = escape
    text = [f'<b>📊 Продажи за неделю {day(r["since"])}–{day(r["until"])}</b>']
    if not r['complete']: text.append('⚠️ <i>Продажи за часть дней ещё не загружены — цифры могут измениться.</i>')
    text.append('\n'.join(f'<b>{e(l)}</b>' if l.startswith(('Общее', 'По прогнозу', 'Итог ')) else e(l) for l in summary_lines(r)))
    t = r['week_total']
    week = [f'{e(p["name"])}: {e(money(p["now"]))} ({e(percent(change(p["now"], p["before"])))}), {number(p["units"])} шт' for p in r['week']]
    week.append(f'<b>Итого: {e(money(t["now"]))} ({e(percent(change(t["now"], t["before"])))})</b>')
    text.append('<b>Неделя к прошлой</b>\n'+'\n'.join(week))
    attention = attention_lines(r)
    if attention: text.append('<b>Требует внимания</b>\n<blockquote expandable>'+'\n'.join(e(t) for t in attention)+'</blockquote>')
    return '\n\n'.join(text)[:4096]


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
    """Send the rich message; on a refusal other than access, the plain one. Returns the method used."""
    to = destination(target)
    try:
        call(token, 'sendRichMessage', {**to, 'rich_message': {'html': rich_html(r), 'skip_entity_detection': True}}, base=base)
        return 'sendRichMessage'
    except TelegramError as error:
        if error.status in (401, 403): raise
    call(token, 'sendMessage', {**to, 'text': plain_html(r), 'parse_mode': 'HTML', 'link_preview_options': {'is_disabled': True}}, base=base)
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
